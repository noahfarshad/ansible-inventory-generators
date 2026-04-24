#!/usr/bin/env python3
"""
HP OneView to Ansible Dynamic Inventory Generator by Noah Farshad
Generates complete inventory from OneView 6.6, 8.9, and 10.0
Fully dynamic - all parameters passed via command-line or environment variables
"""

import json
import yaml
import sys
import os
import argparse
import requests
import urllib3
from datetime import datetime

# Disable SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# API version mapping
API_VERSIONS = {
    '6.6': 3800,
    '8.9': 6400,
    '10.0': 7600
}

def parse_arguments():
    """Parse command-line arguments"""
    parser = argparse.ArgumentParser(
        description='Generate Ansible inventory from HP OneView',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --oneview-host oneview.example.com --oneview-user Administrator --oneview-password pass --version 8.9
  %(prog)s --oneview-host oneview.example.com --oneview-user admin --version 10.0 --output-dir /tmp
  
Environment Variables:
  ONEVIEW_HOST        OneView hostname
  ONEVIEW_USER        OneView username  
  ONEVIEW_PASSWORD    OneView password
  ONEVIEW_VERSION     OneView version (6.6, 8.9, or 10.0)
  INVENTORY_DIR       Output directory for inventory files
        """
    )
    
    # OneView connection arguments (REQUIRED)
    parser.add_argument(
        '--oneview-host',
        default=os.getenv('ONEVIEW_HOST'),
        required='ONEVIEW_HOST' not in os.environ,
        help='OneView hostname or IP address (REQUIRED)'
    )
    parser.add_argument(
        '--oneview-user',
        default=os.getenv('ONEVIEW_USER'),
        required='ONEVIEW_USER' not in os.environ,
        help='OneView username (REQUIRED) - use "local\\username" for local accounts or "domain\\username" for domain'
    )
    parser.add_argument(
        '--local-account',
        action='store_true',
        help='Use local account authentication (adds "local\\" prefix automatically)'
    )
    parser.add_argument(
        '--oneview-password',
        default=os.getenv('ONEVIEW_PASSWORD'),
        required='ONEVIEW_PASSWORD' not in os.environ,
        help='OneView password (REQUIRED)'
    )
    parser.add_argument(
        '--oneview-version',
        default=os.getenv('ONEVIEW_VERSION', '8.9'),
        choices=['6.6', '8.9', '10.0'],
        help='OneView version (default: 8.9)'
    )
    
    # Output options
    parser.add_argument(
        '--output-dir',
        default=os.getenv('INVENTORY_DIR', '/home/ansible/inventories/oneview'),
        help='Directory to save inventory file (default: /home/ansible/inventories/oneview)'
    )
    parser.add_argument(
        '--output-format',
        choices=['yaml', 'json'],
        default='yaml',
        help='Output format (default: yaml)'
    )
    
    # Filtering options
    parser.add_argument(
        '--skip-powered-off',
        action='store_true',
        help='Skip powered-off servers'
    )
    parser.add_argument(
        '--require-ip',
        action='store_true',
        help='Only include servers with IP addresses'
    )
    parser.add_argument(
        '--verify-ssl',
        action='store_true',
        help='Verify SSL certificates (default: False)'
    )
    
    return parser.parse_args()

def authenticate_oneview(host, user, password, version, verify_ssl, use_local_account=False):
    """Authenticate to OneView and return session ID"""
    api_version = API_VERSIONS.get(version, 6400)
    url = f"https://{host}/rest/login-sessions"
    
    headers = {
        'X-API-Version': str(api_version),
        'Content-Type': 'application/json'
    }
    
    # Build authentication payload
    payload = {
        'userName': user,
        'password': password
    }
    
    # Add authLoginDomain for local accounts (like the web UI dropdown)
    if use_local_account:
        payload['authLoginDomain'] = 'Local'
        print(f"Using local account authentication with domain: Local")
    
    # Bypass proxy for OneView connections
    proxies = {
        'http': None,
        'https': None
    }
    
    try:
        print(f"Connecting to OneView {version} at {host}...")
        print(f"Authentication payload: userName={user}")
        response = requests.post(url, headers=headers, json=payload, verify=verify_ssl, proxies=proxies, timeout=30)
        response.raise_for_status()
        
        session_id = response.json().get('sessionID')
        print(f"✓ Successfully authenticated to OneView (API {api_version})")
        return session_id, api_version
        
    except requests.exceptions.RequestException as e:
        print(f"✗ Failed to authenticate to OneView: {e}", file=sys.stderr)
        if hasattr(e, 'response') and e.response is not None:
            try:
                error_details = e.response.json()
                print(f"OneView error details: {error_details}", file=sys.stderr)
            except:
                print(f"Response text: {e.response.text}", file=sys.stderr)
        sys.exit(1)

def get_server_hardware(host, session_id, api_version, verify_ssl):
    """Get all server hardware from OneView"""
    url = f"https://{host}/rest/server-hardware"
    
    headers = {
        'X-API-Version': str(api_version),
        'Auth': session_id,
        'Content-Type': 'application/json'
    }
    
    # Bypass proxy for OneView connections
    proxies = {
        'http': None,
        'https': None
    }
    
    try:
        print("Retrieving server hardware from OneView...")
        response = requests.get(url, headers=headers, verify=verify_ssl, proxies=proxies, timeout=60)
        response.raise_for_status()
        
        data = response.json()
        servers = data.get('members', [])
        print(f"✓ Retrieved {len(servers)} servers from OneView")
        return servers
        
    except requests.exceptions.RequestException as e:
        print(f"✗ Failed to retrieve servers: {e}", file=sys.stderr)
        sys.exit(1)

def get_server_profiles(host, session_id, api_version, verify_ssl):
    """Get all server profiles from OneView"""
    url = f"https://{host}/rest/server-profiles"
    
    headers = {
        'X-API-Version': str(api_version),
        'Auth': session_id,
        'Content-Type': 'application/json'
    }
    
    # Bypass proxy for OneView connections
    proxies = {
        'http': None,
        'https': None
    }
    
    try:
        print("Retrieving server profiles from OneView...")
        response = requests.get(url, headers=headers, verify=verify_ssl, proxies=proxies, timeout=60)
        response.raise_for_status()
        
        data = response.json()
        profiles = data.get('members', [])
        
        # Create mapping of server URI to profile
        profile_map = {}
        for profile in profiles:
            server_uri = profile.get('serverHardwareUri')
            if server_uri:
                profile_map[server_uri] = profile
        
        print(f"✓ Retrieved {len(profiles)} server profiles from OneView")
        return profile_map
        
    except requests.exceptions.RequestException as e:
        print(f"✗ Failed to retrieve server profiles: {e}", file=sys.stderr)
        return {}

def sanitize_name(name):
    """Sanitize hostname for Ansible inventory"""
    if not name:
        return 'unknown'
    return name.replace(' ', '_').replace('.', '_').replace('-', '_').lower()

def generate_inventory(servers, profiles, args):
    """Generate Ansible inventory from OneView servers"""
    
    inventory = {
        'all': {
            'children': {
                'oneview_servers': {},
                'powered_on': {},
                'powered_off': {}, 
                'managed': {},
                'monitored': {},
                'has_profile': {},
                'no_profile': {}
            }
        },
        'oneview_servers': {
            'hosts': {}
        },
        'powered_on': {
            'hosts': {}
        },
        'powered_off': {
            'hosts': {}
        },
        'managed': {
            'hosts': {}
        },
        'monitored': {
            'hosts': {}
        },
        'has_profile': {
            'hosts': {}
        },
        'no_profile': {
            'hosts': {}
        }
    }
    
    stats = {
        'total': len(servers),
        'processed': 0,
        'powered_on': 0,
        'powered_off': 0,
        'managed': 0,
        'monitored': 0,
        'with_profile': 0,
        'skipped': 0
    }
    
    print("\nProcessing servers...")
    
    for server in servers:
        server_name = server.get('name', 'unknown')
        server_uri = server.get('uri', '')
        power_state = server.get('powerState', 'Unknown')
        state = server.get('state', 'Unknown')
        
        # Apply filters
        if args.skip_powered_off and power_state == 'Off':
            stats['skipped'] += 1
            continue
        
        # Get management IP
        mp_ip_addresses = server.get('mpHostInfo', {}).get('mpIpAddresses', [])
        mgmt_ip = mp_ip_addresses[0].get('address', '') if mp_ip_addresses else ''
        mp_hostname = server.get('mpHostInfo', {}).get('mpHostName', '')
        
        if args.require_ip and not mgmt_ip:
            stats['skipped'] += 1
            continue
        
        # Get profile information
        profile = profiles.get(server_uri, {})
        profile_name = profile.get('name', '')
        
        # Sanitize hostname
        hostname = sanitize_name(server_name)
        
        # Build host variables
        hostvars = {
            'ansible_host': mgmt_ip if mgmt_ip else mp_hostname,
            'oneview_name': server_name,
            'oneview_state': state,
            'oneview_power_state': power_state,
            'oneview_model': server.get('model', 'Unknown'),
            'oneview_serial_number': server.get('serialNumber', 'Unknown'),
            'oneview_uuid': server.get('uuid', ''),
            'oneview_mgmt_ip': mgmt_ip,
            'oneview_ilo_hostname': mp_hostname,
            'oneview_uri': server_uri,
            'oneview_profile_name': profile_name,
            'oneview_rom_version': server.get('romVersion', ''),
            'oneview_ilo_version': server.get('mpFirmwareVersion', '')
        }
        
        # Add optional fields if present
        if server.get('processorType'):
            hostvars['oneview_processor'] = server.get('processorType')
            hostvars['oneview_processor_count'] = server.get('processorCount', 0)
            hostvars['oneview_processor_cores'] = server.get('processorCoreCount', 0)
        
        if server.get('memoryMb'):
            hostvars['oneview_memory_mb'] = server.get('memoryMb')
            hostvars['oneview_memory_gb'] = round(server.get('memoryMb', 0) / 1024, 2)
        
        # Add to main group
        inventory['oneview_servers']['hosts'][hostname] = hostvars
        
        # Add to power state groups
        if power_state == 'On':
            inventory['powered_on']['hosts'][hostname] = {}
            stats['powered_on'] += 1
        else:
            inventory['powered_off']['hosts'][hostname] = {}
            stats['powered_off'] += 1
        
        # Add to state groups
        if state == 'Managed':
            inventory['managed']['hosts'][hostname] = {}
            stats['managed'] += 1
        elif state == 'Monitored':
            inventory['monitored']['hosts'][hostname] = {}
            stats['monitored'] += 1
        
        # Add to profile groups
        if profile_name:
            inventory['has_profile']['hosts'][hostname] = {}
            stats['with_profile'] += 1
        else:
            inventory['no_profile']['hosts'][hostname] = {}
        
        # Add to model groups (dynamic)
        model_group = f"model_{sanitize_name(server.get('model', 'unknown'))}"
        if model_group not in inventory:
            inventory[model_group] = {'hosts': {}}
            inventory['all']['children'][model_group] = {}
        inventory[model_group]['hosts'][hostname] = {}
        
        stats['processed'] += 1
        print(f"  ✓ {server_name} ({power_state}, {state})")
    
    return inventory, stats

def save_inventory(inventory, args, stats, oneview_host):
    """Save inventory in INI format with group_vars and host_vars directories"""
    
    # Create base output directory if needed
    os.makedirs(args.output_dir, exist_ok=True)
    
    # Create subdirectory for this OneView instance
    oneview_short_name = oneview_host.split('.')[0]
    instance_dir = os.path.join(args.output_dir, oneview_short_name)
    os.makedirs(instance_dir, exist_ok=True)
    
    # Create group_vars and host_vars directories
    group_vars_dir = os.path.join(instance_dir, 'group_vars')
    host_vars_dir = os.path.join(instance_dir, 'host_vars')
    os.makedirs(group_vars_dir, exist_ok=True)
    os.makedirs(host_vars_dir, exist_ok=True)
    
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    
    # Main inventory file (INI format, no extension)
    inventory_file = os.path.join(instance_dir, 'inventory')
    
    print(f"\nGenerating inventory files...")
    
    # ========================================
    # 1. Generate INI Inventory File
    # ========================================
    ini_content = []
    ini_content.append(f"# Ansible Inventory - Auto-generated from HP OneView")
    ini_content.append(f"# Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    ini_content.append(f"# OneView: {oneview_host}")
    ini_content.append("")
    
    # Top-level groups structure
    ini_content.append("# Top-level group")
    ini_content.append("[oneview_servers:children]")
    ini_content.append("powered_on")
    ini_content.append("powered_off")
    ini_content.append("")
    
    # Powered on/off parent groups
    ini_content.append("[powered_on:children]")
    powered_on_groups = []
    for hostname, hostvars in inventory['oneview_servers']['hosts'].items():
        if hostvars.get('oneview_power_state') == 'On':
            # Extract group name from hostname pattern (before first number or hyphen)
            import re
            match = re.match(r'^([a-z]+)', hostname)
            if match:
                group_name = match.group(1)
                if group_name not in powered_on_groups:
                    powered_on_groups.append(group_name)
    
    for group in sorted(set(powered_on_groups)):
        ini_content.append(group)
    ini_content.append("")
    
    ini_content.append("[powered_off:children]")
    powered_off_groups = []
    for hostname, hostvars in inventory['oneview_servers']['hosts'].items():
        if hostvars.get('oneview_power_state') != 'On':
            import re
            match = re.match(r'^([a-z]+)', hostname)
            if match:
                group_name = match.group(1)
                if group_name not in powered_off_groups:
                    powered_off_groups.append(group_name)
    
    for group in sorted(set(powered_off_groups)):
        ini_content.append(group)
    ini_content.append("")
    
    # Group hosts by hostname prefix
    groups = {}
    for hostname, hostvars in inventory['oneview_servers']['hosts'].items():
        # Extract group from hostname (letters before first number/hyphen)
        import re
        match = re.match(r'^([a-z]+)', hostname)
        if match:
            group_name = match.group(1)
        else:
            group_name = 'other'
        
        if group_name not in groups:
            groups[group_name] = []
        groups[group_name].append(hostname)
    
    # Write each group section
    for group_name in sorted(groups.keys()):
        ini_content.append(f"[{group_name}]")
        for hostname in sorted(groups[group_name]):
            ini_content.append(hostname)
        ini_content.append("")
    
    # Write inventory file
    with open(inventory_file, 'w') as f:
        f.write('\n'.join(ini_content))
    os.chmod(inventory_file, 0o644)
    print(f"✓ Inventory file: {inventory_file}")
    
    # ========================================
    # 2. Generate group_vars/all.yml
    # ========================================
    all_vars = {
        '# Common variables for all OneView servers': None,
        'oneview_host': oneview_host,
        'oneview_api_version': API_VERSIONS.get(args.oneview_version, 6400),
        'generated_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    
    all_vars_file = os.path.join(group_vars_dir, 'all.yml')
    with open(all_vars_file, 'w') as f:
        f.write("---\n")
        f.write(f"# Common variables for all OneView servers\n")
        f.write(f"# Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write(f"oneview_host: {oneview_host}\n")
        f.write(f"oneview_api_version: {API_VERSIONS.get(args.oneview_version, 6400)}\n")
    os.chmod(all_vars_file, 0o644)
    print(f"✓ Group vars (all): {all_vars_file}")
    
    # ========================================
    # 3. Generate group_vars for each group
    # ========================================
    for group_name in sorted(groups.keys()):
        group_vars_file = os.path.join(group_vars_dir, f"{group_name}.yml")
        
        # Sample group vars template
        with open(group_vars_file, 'w') as f:
            f.write("---\n")
            f.write(f"# Variables for {group_name}\n")
            f.write(f"# Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("#\n")
            f.write("# Customize these variables as needed\n\n")
            
            f.write("# Ansible Connection Settings\n")
            f.write('ansible_connection: "ssh"\n')
            f.write('ansible_user: "{{ oneview_default_user }}"\n\n')
            
            f.write("# OneView Integration\n")
            f.write(f'oneview_group: "{group_name}"\n')
        
        os.chmod(group_vars_file, 0o644)
    
    print(f"✓ Group vars files: {len(groups)} groups created")
    
    # ========================================
    # 4. Generate host_vars for each host
    # ========================================
    for hostname, hostvars in inventory['oneview_servers']['hosts'].items():
        host_vars_file = os.path.join(host_vars_dir, f"{hostname}.yml")
        
        with open(host_vars_file, 'w') as f:
            f.write("---\n")
            f.write(f"# Host variables for {hostname}\n")
            f.write(f"# Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            
            f.write("# IP Addresses\n")
            f.write(f"ansible_host: {hostvars.get('ansible_host', 'N/A')}\n")
            if hostvars.get('oneview_mgmt_ip'):
                f.write(f"oneview_mgmt_ip: {hostvars['oneview_mgmt_ip']}\n")
            if hostvars.get('oneview_ilo_hostname'):
                f.write(f"oneview_ilo_hostname: {hostvars['oneview_ilo_hostname']}\n")
            f.write("\n")
            
            f.write("# OneView Metadata\n")
            f.write(f"oneview_name: {hostvars.get('oneview_name', 'N/A')}\n")
            f.write(f"oneview_uri: {hostvars.get('oneview_uri', 'N/A')}\n")
            f.write(f"oneview_state: {hostvars.get('oneview_state', 'N/A')}\n")
            f.write(f"oneview_power_state: {hostvars.get('oneview_power_state', 'N/A')}\n")
            if hostvars.get('oneview_profile_name'):
                f.write(f"oneview_profile_name: {hostvars['oneview_profile_name']}\n")
            f.write("\n")
            
            f.write("# Hardware Specifications\n")
            f.write(f"oneview_model: {hostvars.get('oneview_model', 'N/A')}\n")
            f.write(f"oneview_serial_number: {hostvars.get('oneview_serial_number', 'N/A')}\n")
            f.write(f"oneview_uuid: {hostvars.get('oneview_uuid', 'N/A')}\n")
            
            if hostvars.get('oneview_processor'):
                f.write(f"oneview_processor: {hostvars['oneview_processor']}\n")
                f.write(f"oneview_processor_count: {hostvars.get('oneview_processor_count', 0)}\n")
                f.write(f"oneview_processor_cores: {hostvars.get('oneview_processor_cores', 0)}\n")
            
            if hostvars.get('oneview_memory_gb'):
                f.write(f"oneview_memory_mb: {hostvars.get('oneview_memory_mb', 0)}\n")
                f.write(f"oneview_memory_gb: {hostvars['oneview_memory_gb']}\n")
            
            if hostvars.get('oneview_rom_version'):
                f.write(f"\noneview_rom_version: {hostvars['oneview_rom_version']}\n")
            if hostvars.get('oneview_ilo_version'):
                f.write(f"oneview_ilo_version: {hostvars['oneview_ilo_version']}\n")
        
        os.chmod(host_vars_file, 0o644)
    
    print(f"✓ Host vars files: {len(inventory['oneview_servers']['hosts'])} hosts created")
    
    # ========================================
    # 5. Create symbolic link
    # ========================================
    symlink_name = f"{oneview_short_name}_latest"
    symlink_path = os.path.join(args.output_dir, symlink_name)
    
    if os.path.islink(symlink_path):
        os.remove(symlink_path)
    
    os.symlink(instance_dir, symlink_path)
    print(f"✓ Symbolic link: {symlink_path} -> {instance_dir}")
    
    # Calculate total file size
    total_size = 0
    for root, dirs, files in os.walk(instance_dir):
        for f in files:
            fp = os.path.join(root, f)
            total_size += os.path.getsize(fp)
    
    return inventory_file, instance_dir, total_size

def main():
    """Main execution function"""
    
    # Print header
    print("=" * 70)
    print("HP OneView to Ansible Dynamic Inventory Generator")
    print("=" * 70)
    print()
    
    # Parse arguments
    args = parse_arguments()
    
    # Authenticate to OneView
    session_id, api_version = authenticate_oneview(
        args.oneview_host,
        args.oneview_user,
        args.oneview_password,
        args.oneview_version,
        args.verify_ssl,
        args.local_account
    )
    
    # Get server hardware
    servers = get_server_hardware(
        args.oneview_host,
        session_id,
        api_version,
        args.verify_ssl
    )
    
    # Get server profiles
    profiles = get_server_profiles(
        args.oneview_host,
        session_id,
        api_version,
        args.verify_ssl
    )
    
    # Generate inventory
    inventory, stats = generate_inventory(servers, profiles, args)
    
    # Save inventory
    inventory_file, instance_dir, total_size = save_inventory(inventory, args, stats, args.oneview_host)
    
    # ========================================
    # Print Final Summary
    # ========================================
    oneview_short_name = args.oneview_host.split('.')[0]
    symlink_name = f"{oneview_short_name}_latest"
    symlink_path = os.path.join(args.output_dir, symlink_name)
    
    print("\n" + "=" * 70)
    print("✓✓✓ SUCCESS ✓✓✓")
    print("=" * 70)
    sys.stdout.flush()
    print(f"OneView Instance: {args.oneview_host}")
    print(f"Instance Directory: {instance_dir}")
    print(f"Inventory File: {inventory_file}")
    print(f"Symbolic Link: {symlink_path} -> {instance_dir}")
    print(f"Total Size: {total_size:,} bytes")
    print(f"\nDirectory Structure:")
    print(f"  {instance_dir}/")
    print(f"  ├── inventory           (INI format)")
    print(f"  ├── group_vars/")
    print(f"  │   ├── all.yml")
    print(f"  │   └── <group>.yml     ({len([f for f in os.listdir(os.path.join(instance_dir, 'group_vars')) if f.endswith('.yml')]) - 1} groups)")
    print(f"  └── host_vars/")
    print(f"      └── <host>.yml      ({len(os.listdir(os.path.join(instance_dir, 'host_vars')))} hosts)")
    print(f"\nServer Statistics:")
    print(f"  Total Servers:    {stats['total']}")
    print(f"  Processed:        {stats['processed']}")
    print(f"  Skipped:          {stats['skipped']}")
    print(f"\nPower State:")
    print(f"  Powered On:       {stats['powered_on']}")
    print(f"  Powered Off:      {stats['powered_off']}")
    print(f"\nManagement State:")
    print(f"  Managed:          {stats['managed']}")
    print(f"  Monitored:        {stats['monitored']}")
    print(f"\nProfile Status:")
    print(f"  With Profile:     {stats['with_profile']}")
    print(f"  Without Profile:  {stats['processed'] - stats['with_profile']}")
    print(f"\nUsage:")
    print(f"  ansible all -i {symlink_path}/inventory --list-hosts")
    print(f"  ansible-playbook -i {symlink_path}/inventory playbook.yml")
    print(f"  ansible powered_on -i {symlink_path}/inventory -m ping")
    print("=" * 70)
    sys.stdout.flush()
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
