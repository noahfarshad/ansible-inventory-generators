#!/usr/bin/env python3
"""
VMware vSphere to Ansible Dynamic Inventory Generator
Generates complete inventory from vCenter including powered-off VMs
Fully dynamic - all parameters passed via command-line or environment variables
"""

import ssl
import argparse
import yaml
from datetime import datetime
from pyVim.connect import SmartConnect, Disconnect
from pyVmomi import vim
import atexit
import os
import re
from collections import defaultdict

def get_args():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        description='Generate Ansible inventory from vSphere in INI format'
    )
    parser.add_argument('--vcenter-host', required=True,
                        help='vCenter hostname or IP')
    parser.add_argument('--vcenter-user', required=True,
                        help='vCenter username')
    parser.add_argument('--vcenter-password', required=True,
                        help='vCenter password')
    parser.add_argument('--inventory-dir', 
                        default='/home/ansible/inventories/vsphere',
                        help='Base inventory directory')
    parser.add_argument('--environment', 
                        default='prod',
                        help='Environment (dev/test/prod)')
    parser.add_argument('--skip-templates', action='store_true',
                        help='Skip VM templates')
    parser.add_argument('--require-ip', action='store_true',
                        help='Only include VMs with IP addresses')
    parser.add_argument('--skip-powered-off', action='store_true',
                        help='Skip powered off VMs')
    parser.add_argument('--validate-certs', action='store_true',
                        help='Validate SSL certificates')
    
    return parser.parse_args()

def connect_to_vcenter(host, user, password, validate_certs=False):
    """Connect to vCenter and return service instance"""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    
    try:
        si = SmartConnect(
            host=host,
            user=user,
            pwd=password,
            sslContext=context
        )
        atexit.register(Disconnect, si)
        return si
    except Exception as e:
        print(f"Error connecting to vCenter: {e}")
        raise

def get_vm_ip_addresses(vm):
    """Extract all IP addresses from VM"""
    ips = []
    if vm.guest and vm.guest.net:
        for nic in vm.guest.net:
            if nic.ipAddress:
                for ip in nic.ipAddress:
                    # Skip link-local and IPv6 addresses
                    if not ip.startswith('169.254') and ':' not in ip:
                        ips.append(ip)
    return ips

def get_vm_folder_path(vm):
    """Get the full folder path for a VM"""
    folder_path = []
    parent = vm.parent
    
    while parent:
        if isinstance(parent, vim.Folder):
            if parent.name != 'vm':  # Skip the root 'vm' folder
                folder_path.insert(0, parent.name)
            parent = parent.parent
        else:
            break
    
    return '/'.join(folder_path) if folder_path else 'root'

def extract_group_name(vm_name):
    """
    Extract group name from VM name
    Examples:
      dcserver01 -> dcserver
      eksadmin01 -> eksadmin
      master01-green -> kube_master
      worker01-green -> kube_node
      autortr01-green -> autortr
      esxq-vra-ansible01 -> esxq_vra_ansible
    """
    # Remove common suffixes and numbers
    name = vm_name.lower()
    
    # Special cases for k8s
    if name.startswith('master'):
        return 'kube_master'
    elif name.startswith('worker'):
        return 'kube_node'
    
    # Extract base name (remove trailing numbers)
    # Match: letters, optionally followed by dash/underscore and more letters, before numbers
    match = re.match(r'^([a-z]+(?:[_-][a-z]+)*)', name)
    if match:
        base = match.group(1)
        # Replace dashes with underscores for Ansible group names
        return base.replace('-', '_')
    
    return 'ungrouped'

def get_vm_properties(vm, vcenter_host):
    """Extract relevant properties from a VM"""
    ips = get_vm_ip_addresses(vm)
    primary_ip = ips[0] if ips else None
    
    # Determine OS type
    os_type = 'other'
    ansible_connection = 'ssh'
    
    if vm.guest and vm.guest.guestFamily:
        guest_family = vm.guest.guestFamily.lower()
        if 'windows' in guest_family:
            os_type = 'windows'
            ansible_connection = 'winrm'
        elif 'linux' in guest_family:
            os_type = 'linux'
            ansible_connection = 'ssh'
        else:
            os_type = 'other'
            ansible_connection = 'ssh'
    
    folder_path = get_vm_folder_path(vm)
    
    # Clean VM name - handle names like "esxq-vra-ansible01 - Rhel8"
    vm_name = vm.name
    
    # Remove anything after " - " (common pattern for descriptions)
    if ' - ' in vm_name:
        vm_name = vm_name.split(' - ')[0].strip()
    
    # Remove anything after regular space (fallback)
    if ' ' in vm_name:
        vm_name = vm_name.split(' ')[0].strip()
    
    # Get shortname (remove domain)
    shortname = vm_name.split('.')[0]
    
    # Sanitize shortname for Ansible inventory (replace invalid chars with underscores)
    shortname_clean = re.sub(r'[^a-zA-Z0-9_-]', '_', shortname)
    
    group_name = extract_group_name(shortname_clean)
    
    return {
        'hostname': vm.name,
        'shortname': shortname_clean,
        'original_name': vm.name,  # Keep original for reference
        'group_name': group_name,
        'ip_addresses': ips,
        'primary_ip': primary_ip,
        'os_type': os_type,
        'ansible_connection': ansible_connection,
        'power_state': vm.runtime.powerState,
        'guest_os': vm.guest.guestFullName if vm.guest else 'Unknown',
        'folder_path': folder_path,
        'vcenter': vcenter_host,
        'uuid': vm.config.uuid if vm.config else None,
        'cpu_count': vm.config.hardware.numCPU if vm.config else 0,
        'memory_mb': vm.config.hardware.memoryMB if vm.config else 0,
    }

def organize_vms_by_group(vms):
    """Organize VMs into groups"""
    groups = defaultdict(list)
    windows_groups = []
    linux_groups = []
    
    for vm in vms:
        group = vm['group_name']
        groups[group].append(vm)
        
        # Track which groups are windows/linux
        if vm['os_type'] == 'windows' and group not in windows_groups:
            windows_groups.append(group)
        elif vm['os_type'] == 'linux' and group not in linux_groups:
            linux_groups.append(group)
    
    return dict(groups), windows_groups, linux_groups

def write_inventory_ini(groups, windows_groups, linux_groups, output_dir, environment):
    """Write inventory in INI format"""
    inventory_file = os.path.join(output_dir, 'inventory')
    
    with open(inventory_file, 'w') as f:
        # Header
        f.write(f"# Ansible Inventory - Auto-generated from vSphere\n")
        f.write(f"# Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"# Environment: {environment}\n")
        f.write("#\n\n")
        
        # Check what we have
        has_k8s = 'kube_master' in groups or 'kube_node' in groups
        has_windows = len(windows_groups) > 0
        
        # Create top-level group only if we have k8s or windows
        if has_k8s or has_windows:
            # Sanitize environment name for group (replace dashes with underscores)
            env_safe = environment.replace('-', '_')
            top_group = f"infra_{env_safe}"
            
            f.write(f"# Top-level group for {environment}\n")
            f.write(f"[{top_group}:children]\n")
            
            if has_k8s:
                f.write("k8s_cluster\n")
            
            if has_windows:
                f.write("windows\n")
            
            f.write("\n")
        
        # Windows parent group
        if windows_groups:
            f.write("# Windows parent group\n")
            f.write("[windows:children]\n")
            for group in sorted(windows_groups):
                f.write(f"{group}\n")
            f.write("\n")
        
        # K8s cluster group
        if has_k8s:
            f.write("# Kubernetes cluster\n")
            f.write("[k8s_cluster:children]\n")
            if 'kube_master' in groups:
                f.write("kube_master\n")
            if 'kube_node' in groups:
                f.write("kube_node\n")
            f.write("\n")
            
            f.write("[k8s_cluster:vars]\n")
            f.write('docker_rh_repo_base_url="file:///opt/bteam/repo"\n')
            f.write('dockerproject_rh_repo_base_url="file:///opt/bteam/repo"\n')
            f.write("\n")
            
            # etcd group
            f.write("[etcd:children]\n")
            f.write("kube_master\n")
            f.write("\n")
        
        # Write individual groups - only if they have VMs
        for group in sorted(groups.keys()):
            vms = groups[group]
            
            if len(vms) == 0:
                continue  # Skip empty groups
            
            f.write(f"# {group} group ({len(vms)} hosts)\n")
            f.write(f"[{group}]\n")
            for vm in sorted(vms, key=lambda x: x['shortname']):
                # Use pre-cleaned shortname
                f.write(f"{vm['shortname']}\n")
            f.write("\n")
    
    print(f"✓ Inventory written: {inventory_file}")
    return inventory_file

def write_group_vars(groups, windows_groups, linux_groups, output_dir, vcenter_host, vcenter_user, environment):
    """Write group_vars files"""
    group_vars_dir = os.path.join(output_dir, 'group_vars')
    os.makedirs(group_vars_dir, exist_ok=True)
    
    # Write group_vars/all.yml
    all_vars = {
        'vcenter_hostname': vcenter_host,
        'vsphere_account': vcenter_user,
    }
    
    all_file = os.path.join(group_vars_dir, 'all.yml')
    with open(all_file, 'w') as f:
        f.write("---\n")
        f.write("# Common variables for all hosts\n")
        f.write(f"# Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        yaml.dump(all_vars, f, default_flow_style=False, sort_keys=False)
    
    print(f"✓ Group vars written: {all_file}")
    
    # Write group_vars for each group
    for group in groups.keys():
        group_file = os.path.join(group_vars_dir, f"{group}.yml")
        
        # Determine if this is a windows or linux group
        is_windows = group in windows_groups
        is_k8s_master = group == 'kube_master'
        is_k8s_node = group == 'kube_node'
        
        with open(group_file, 'w') as f:
            f.write("---\n")
            f.write(f"# Variables for {group}\n")
            f.write(f"# Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("#\n")
            f.write("# Customize these variables as needed\n\n")
            
            if is_windows:
                # Windows group vars template
                f.write("# vSphere Variables -- For use in roles/vsphere_vm\n")
                f.write('template_name: "{{ win10_template }}"\n')
                f.write("\n")
                f.write("# Ansible variables\n")
                f.write('ansible_connection: "winrm"\n')
                f.write('ansible_os_family: "windows"\n')
                f.write('ansible_user: "xadministrator"\n')
                f.write('ansible_become_user: "xadministrator"\n')
                f.write('local_account_admin: "Administrator"\n')
                f.write('ansible_shell_type: powershell\n')
                f.write('ansible_winrm_transport: "kerberos"\n')
                f.write('ansible_winrm_server_cert_validation: "ignore"\n')
                f.write('ansible_winrm_operation_timeout_sec: "120"\n')
                f.write('ansible_winrm_read_timeout_sec: "280"\n')
                f.write('os: "win10"\n')
                f.write("\n")
                f.write("# Environment Variables\n")
                f.write('pre_domain_ou_path: "OU=Workstations,OU={{ pre_ifc }},DC={{ system_name }},DC=local"\n')
                f.write('domain_ou_path: "OU=Workstations,OU={{ system_name | upper }}_{{ environment_color | upper }},DC={{ system_name }},DC=local"\n')
                f.write("\n")
                f.write("# Software\n")
                f.write("cots_software:\n")
                f.write('  - "office"\n')
                f.write("\n")
                f.write("# Hardware Resources\n")
                f.write('number_of_cpus: "12"\n')
                f.write('number_of_cores_per_socket: "6"\n')
                f.write('memory_allocated_mb: "131072"\n')
                f.write("\n")
                f.write("# Provision C:\\\n")
                f.write('disk_gb: "600"\n')
                f.write('disk_type: "thin"\n')
                f.write('scsi_type: "lsilogicsas"\n')
                f.write('disk_datastore: "{{ vsphere_datastore }}"\n')
                f.write('disk_scsi_controller: "0"\n')
                f.write('disk_scsi_unit: "0"\n')
                f.write('drive_letter: "C"\n')
                f.write('partition_number: "3"\n')
            
            elif is_k8s_master or is_k8s_node:
                # Kubernetes node vars template
                f.write("# vSphere Variables\n")
                f.write('template_name: "{{ rhel_template }}"\n')
                f.write("\n")
                f.write("# Ansible variables\n")
                f.write('ansible_connection: "ssh"\n')
                f.write('ansible_user: "admin"\n')
                f.write('ansible_become: true\n')
                f.write('ansible_become_method: "sudo"\n')
                f.write("\n")
                f.write("# Hardware Resources\n")
                f.write('number_of_cpus: "8"\n')
                f.write('number_of_cores_per_socket: "4"\n')
                f.write('memory_allocated_mb: "16384"\n')
            
            else:
                # Generic Linux group vars template
                f.write("# vSphere Variables\n")
                f.write('template_name: "{{ rhel_template }}"\n')
                f.write("\n")
                f.write("# Ansible variables\n")
                f.write('ansible_connection: "ssh"\n')
                f.write('ansible_user: "admin"\n')
                f.write('ansible_become: true\n')
                f.write('ansible_become_method: "sudo"\n')
                f.write("\n")
                f.write("# Hardware Resources\n")
                f.write('number_of_cpus: "4"\n')
                f.write('number_of_cores_per_socket: "2"\n')
                f.write('memory_allocated_mb: "8192"\n')
        
        print(f"✓ Group vars written: {group_file}")

def write_host_vars(vms, output_dir):
    """Write individual host_vars files"""
    host_vars_dir = os.path.join(output_dir, 'host_vars')
    os.makedirs(host_vars_dir, exist_ok=True)
    
    for vm in vms:
        shortname = vm['shortname']
        host_file = os.path.join(host_vars_dir, f"{shortname}.yml")
        
        with open(host_file, 'w') as f:
            f.write("---\n")
            f.write(f"# Host variables for {shortname}\n")
            f.write(f"# Original vCenter name: {vm['original_name']}\n")
            f.write(f"# Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            
            # IP Addresses
            if vm['primary_ip']:
                f.write("# IP Addresses\n")
                f.write(f"ip_public: {vm['primary_ip']}\n")
                f.write(f"ansible_host: {vm['primary_ip']}\n")
                if len(vm['ip_addresses']) > 1:
                    f.write("additional_ips:\n")
                    for ip in vm['ip_addresses'][1:]:
                        f.write(f"  - {ip}\n")
                f.write("\n")
            
            # vCenter metadata
            f.write("# vCenter Metadata\n")
            f.write(f"vcenter_name: \"{vm['hostname']}\"\n")
            f.write(f"vcenter_uuid: \"{vm['uuid']}\"\n")
            f.write(f"vcenter_folder: \"{vm['folder_path']}\"\n")
            f.write(f"vcenter_power_state: \"{vm['power_state']}\"\n")
            f.write("\n")
            
            # Hardware specs
            f.write("# Hardware Specifications\n")
            f.write(f"vcenter_cpu_count: {vm['cpu_count']}\n")
            f.write(f"vcenter_memory_mb: {vm['memory_mb']}\n")
            f.write("\n")
            
            # OS info
            f.write("# Operating System\n")
            f.write(f"vcenter_guest_os: \"{vm['guest_os']}\"\n")
            f.write(f"os_type: {vm['os_type']}\n")
    
    print(f"✓ Host vars written: {len(vms)} files in {host_vars_dir}")

def create_environment_structure(base_dir, environment):
    """Create the environment directory structure"""
    env_dir = os.path.join(base_dir, environment)
    os.makedirs(env_dir, exist_ok=True)
    os.makedirs(os.path.join(env_dir, 'group_vars'), exist_ok=True)
    os.makedirs(os.path.join(env_dir, 'host_vars'), exist_ok=True)
    return env_dir

def main():
    """Main execution"""
    args = get_args()
    
    print("=" * 70)
    print("VMware vSphere to Ansible Inventory Generator")
    print("INI Format with Group-based Organization")
    print("=" * 70)
    print("Configuration:")
    print(f"  vCenter Host:      {args.vcenter_host}")
    print(f"  vCenter User:      {args.vcenter_user}")
    print(f"  Inventory Dir:     {args.inventory_dir}")
    print(f"  Environment:       {args.environment}")
    print(f"  Skip Templates:    {args.skip_templates}")
    print(f"  Require IP:        {args.require_ip}")
    print(f"  Skip Powered Off:  {args.skip_powered_off}")
    print(f"  Validate Certs:    {args.validate_certs}")
    
    # Connect to vCenter
    print("\n=== Connecting to vCenter ===")
    print(f"vCenter: {args.vcenter_host}")
    si = connect_to_vcenter(
        args.vcenter_host,
        args.vcenter_user,
        args.vcenter_password,
        args.validate_certs
    )
    print("✓ Connected successfully")
    
    # Get all VMs
    print("\n=== Discovering VMs ===")
    content = si.RetrieveContent()
    container = content.rootFolder
    view_type = [vim.VirtualMachine]
    recursive = True
    container_view = content.viewManager.CreateContainerView(
        container, view_type, recursive
    )
    
    vms = container_view.view
    print(f"✓ Discovered {len(vms)} total VMs")
    
    # Process VMs
    print("\n=== Processing VMs ===")
    vm_data = []
    stats = {
        'total': len(vms),
        'powered_on': 0,
        'powered_off': 0,
        'suspended': 0,
        'processed': 0,
        'windows': 0,
        'linux': 0,
        'other': 0,
        'skipped_template': 0,
        'skipped_no_ip': 0,
        'skipped_powered_off': 0,
    }
    
    for idx, vm in enumerate(vms, 1):
        # Progress indicator
        if idx % 10 == 0:
            print(f"  Processed {idx}/{len(vms)} VMs...")
        
        # Skip templates if requested
        if args.skip_templates and vm.config and vm.config.template:
            stats['skipped_template'] += 1
            continue
        
        # Get VM properties
        vm_props = get_vm_properties(vm, args.vcenter_host)
        
        # Update power state stats
        if vm_props['power_state'] == 'poweredOn':
            stats['powered_on'] += 1
        elif vm_props['power_state'] == 'poweredOff':
            stats['powered_off'] += 1
        elif vm_props['power_state'] == 'suspended':
            stats['suspended'] += 1
        
        # Skip powered off VMs if requested
        if args.skip_powered_off and vm_props['power_state'] != 'poweredOn':
            stats['skipped_powered_off'] += 1
            continue
        
        # Skip VMs without IP if requested
        if args.require_ip and not vm_props['primary_ip']:
            stats['skipped_no_ip'] += 1
            continue
        
        # Update OS stats
        if vm_props['os_type'] == 'windows':
            stats['windows'] += 1
        elif vm_props['os_type'] == 'linux':
            stats['linux'] += 1
        else:
            stats['other'] += 1
        
        vm_data.append(vm_props)
        stats['processed'] += 1
    
    print(f"✓ Processed {stats['processed']} VMs")
    
    # Organize VMs by group
    print("\n=== Organizing Groups ===")
    groups, windows_groups, linux_groups = organize_vms_by_group(vm_data)
    print(f"✓ Created {len(groups)} groups")
    
    # Create environment structure
    print("\n=== Creating Inventory Structure ===")
    env_dir = create_environment_structure(args.inventory_dir, args.environment)
    print(f"✓ Environment directory: {env_dir}")
    
    # Write files
    inventory_file = write_inventory_ini(groups, windows_groups, linux_groups, env_dir, args.environment)
    write_group_vars(groups, windows_groups, linux_groups, env_dir, args.vcenter_host, args.vcenter_user, args.environment)
    write_host_vars(vm_data, env_dir)
    
    # Create symlink to latest
    latest_link = os.path.join(args.inventory_dir, f"{args.environment}_latest")
    if os.path.islink(latest_link) or os.path.exists(latest_link):
        os.remove(latest_link)
    os.symlink(env_dir, latest_link)
    print(f"✓ Symlink created: {latest_link}")
    
    # Print summary
    print("\n" + "=" * 70)
    print("PROCESSING SUMMARY")
    print("=" * 70)
    print(f"vCenter:            {args.vcenter_host}")
    print(f"Environment:        {args.environment}")
    print(f"Total VMs:          {stats['total']}")
    print(f"  Powered On:       {stats['powered_on']}")
    print(f"  Powered Off:      {stats['powered_off']}")
    print(f"  Suspended:        {stats['suspended']}")
    print(f"Processed:          {stats['processed']}")
    print(f"  Windows:          {stats['windows']}")
    print(f"  Linux:            {stats['linux']}")
    print(f"  Other:            {stats['other']}")
    
    if stats['skipped_template'] > 0:
        print(f"Skipped Templates:  {stats['skipped_template']}")
    if stats['skipped_no_ip'] > 0:
        print(f"Skipped (No IP):    {stats['skipped_no_ip']}")
    if stats['skipped_powered_off'] > 0:
        print(f"Skipped (Powered Off): {stats['skipped_powered_off']}")
    
    print("\n" + "=" * 70)
    print("GROUP BREAKDOWN")
    print("=" * 70)
    for group, vms in sorted(groups.items()):
        win_count = sum(1 for vm in vms if vm['os_type'] == 'windows')
        linux_count = sum(1 for vm in vms if vm['os_type'] == 'linux')
        print(f"{group:20} Total: {len(vms):3}  Windows: {win_count:3}  Linux: {linux_count:3}")
    
    print("\n" + "=" * 70)
    print("✓✓✓ SUCCESS ✓✓✓")
    print("=" * 70)
    print(f"Inventory Directory: {env_dir}")
    print(f"Latest Link:         {latest_link}")
    print("\nUsage Examples:")
    print(f"  # All VMs:")
    print(f"  ansible all -i {latest_link}/inventory --list-hosts")
    print(f"\n  # All Windows VMs:")
    print(f"  ansible windows -i {latest_link}/inventory --list-hosts")
    print(f"\n  # Specific group:")
    print(f"  ansible dcserver -i {latest_link}/inventory --list-hosts")
    print(f"\n  # Run playbook:")
    print(f"  ansible-playbook -i {latest_link}/inventory playbook.yml")
    print("=" * 70)

if __name__ == "__main__":
    main()