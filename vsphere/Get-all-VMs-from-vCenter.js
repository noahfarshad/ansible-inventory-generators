// ========================================
// Generate vSphere Inventory - SIMPLIFIED
// Environment is derived from vCenter shortname
// ========================================

// Validate inputs
if (!vCenter || vCenter == null) {
    throw "No vCenter provided";
}
if (!vCenter_username || vCenter_username == "") {
    throw "vCenter username is required";
}
if (!vCenter_password || vCenter_password == "") {
    throw "vCenter password is required";
}
if (!ansible_password || ansible_password == "") {
    throw "Ansible password is required";
}

// Configuration
var ANSIBLE_HOST = "ansible.example.com";
var ANSIBLE_USER = "ansible";
var PYTHON_SCRIPT = "/home/ansible/inventories/vsphere/generate_vsphere_inventory.py";
var PYTHON_BIN = "python3.11";

// Extract vCenter hostname and derive environment from it
var vcenterUrl = vCenter.name;
var vcenterHost = vcenterUrl.replace("https://", "").replace(":443/sdk", "").split(":")[0];

// Derive environment from vCenter hostname
var environment = vcenterHost.split('.')[0];

System.log("vCenter Host: " + vcenterHost);
System.log("Environment (derived): " + environment);

// Check if optional parameters exist, if not set defaults
if (typeof skipTemplates === 'undefined') {
    skipTemplates = false;
}
if (typeof requireIP === 'undefined') {
    requireIP = false;
}
if (typeof skipPoweredOff === 'undefined') {
    skipPoweredOff = false;
}

try {
    var session = new SSHSession(ANSIBLE_HOST, ANSIBLE_USER);
    session.connectWithPassword(ansible_password);
    
    // Cleanup old logs
    session.executeCommand("cd /tmp && ls -t inventory_output_*.log 2>/dev/null | tail -n +11 | xargs rm -f 2>/dev/null; true");
    
    // Build and run command
    var timestamp = new Date().getTime();
    var logFile = "/tmp/inventory_output_" + timestamp + ".log";
    
    var command = PYTHON_BIN + " " + PYTHON_SCRIPT;
    command += " --vcenter-host '" + vcenterHost + "'";
    command += " --vcenter-user '" + vCenter_username + "'";
    command += " --vcenter-password '" + vCenter_password + "'";
    command += " --environment '" + environment + "'";
    
    if (skipTemplates === true) {
        command += " --skip-templates";
    }
    if (requireIP === true) {
        command += " --require-ip";
    }
    if (skipPoweredOff === true) {
        command += " --skip-powered-off";
    }
    
    session.executeCommand("nohup " + command + " > " + logFile + " 2>&1 &");
    session.disconnect();
    
    System.log("Generating inventory for: " + vcenterHost);
    System.log("Environment: " + environment);
    System.log("Options:");
    System.log("  Skip Templates: " + skipTemplates);
    System.log("  Require IP: " + requireIP);
    System.log("  Skip Powered Off: " + skipPoweredOff);
    System.log("Waiting 20 seconds...");
    System.sleep(20000);
    
    var latestFile = "/home/ansible/inventories/vsphere/" + environment + "_latest/inventory";
    
    System.log("\n======================================================================");
    System.log("INVENTORY GENERATED");
    System.log("======================================================================");
    System.log("vCenter:     " + vcenterHost);
    System.log("Environment: " + environment);
    System.log("Inventory:   " + latestFile);
    System.log("Log:         " + logFile);
    System.log("======================================================================");
    System.log("");
    System.log("To view statistics:");
    System.log("ssh " + ANSIBLE_USER + "@" + ANSIBLE_HOST + " \\");
    System.log("  'cat " + logFile + " | grep -A 15 PROCESSING'");
    System.log("");
    System.log("======================================================================");
    System.log("ANSIBLE USAGE:");
    System.log("======================================================================");
    System.log("ansible all -i " + latestFile + " --list-hosts");
    System.log("ansible windows -i " + latestFile + " --list-hosts");
    System.log("ansible linux -i " + latestFile + " --list-hosts");
    System.log("======================================================================");
    
    // Create result object as Properties
    result = new Properties();
    result.put("inventoryFilePath", latestFile);
    result.put("logFilePath", logFile);
    result.put("environmentName", environment);
    result.put("vcenterHost", vcenterHost);
    result.put("ansibleHost", ANSIBLE_HOST);
    result.put("timestamp", timestamp.toString());
    result.put("status", "success");
    result.put("message", "Inventory generated successfully");
    
    System.log("\n✓ Workflow completed successfully");
    
} catch (e) {
    System.error("Failed: " + e);
    
    // Even on error, return a result object
    result = new Properties();
    result.put("status", "failed");
    result.put("message", e.toString());
    result.put("inventoryFilePath", "");
    result.put("logFilePath", "");
    result.put("environmentName", "");
    
    throw e;
}