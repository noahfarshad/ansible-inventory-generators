// ========================================
// Generate OneView Inventory - vRO Workflow by Noah Farshad
// ========================================
// This workflow generates Ansible inventory from HP OneView
// Matches the vSphere inventory workflow pattern
//
// Inputs:
//   - oneviewHost (string): OneView hostname (e.g., oneview-tx01.example.com)
//   - oneviewUsername (string): OneView username (e.g., Administrator)
//   - oneviewPassword (SecureString): OneView password
//   - oneviewVersion (string): OneView version (6.6, 8.9, or 10.0)
//   - ansible_password (SecureString): Ansible server password
//   - useLocalAccount (boolean): Use local OneView account (default: true)
//
// Outputs:
//   - inventoryPath (string): Path to generated inventory
//   - inventoryLog (string): Path to execution log
//   - executionStatus (string): SUCCESS or FAILED
// ========================================

// Validate inputs
if (!oneviewHost || oneviewHost == "") {
    throw "OneView hostname is required";
}
if (!oneviewUsername || oneviewUsername == "") {
    throw "OneView username is required";
}
if (!oneviewPassword || oneviewPassword == "") {
    throw "OneView password is required";
}
if (!oneviewVersion || oneviewVersion == "") {
    throw "OneView version is required (6.6, 8.9, or 10.0)";
}
if (!ansible_password || ansible_password == "") {
    throw "Ansible password is required";
}

// Default useLocalAccount to true if not provided
if (typeof useLocalAccount === 'undefined' || useLocalAccount === null) {
    useLocalAccount = true;
}

// Configuration
var ANSIBLE_HOST = "ansible.example.com";
var ANSIBLE_USER = "ansible";
var PYTHON_SCRIPT = "/home/ansible/inventories/oneview/generate_oneview_inventory.py";
var PYTHON_BIN = "python3";

// Extract OneView short name (e.g., esxp-ov01 from oneview-tx01.example.com)
var oneviewShort = oneviewHost.split('.')[0];

// Generate log file path with timestamp
var timestamp = new Date().toISOString().replace(/[:.]/g, '-').substring(0, 19);
var logFile = "/tmp/oneview_inventory_" + oneviewShort + "_" + timestamp + ".log";

System.log("========================================");
System.log("Generate OneView Inventory");
System.log("========================================");
System.log("OneView: " + oneviewHost);
System.log("OneView Version: " + oneviewVersion);
System.log("OneView User: " + oneviewUsername);
System.log("Use Local Account: " + useLocalAccount);
System.log("Ansible Server: " + ANSIBLE_HOST);
System.log("Log File: " + logFile);
System.log("========================================");
System.log("");

try {
    // ========================================
    // Step 1: Connect to Ansible Server
    // ========================================
    System.log("Step 1: Connecting to Ansible server...");
    
    var session = new SSHSession(ANSIBLE_HOST, ANSIBLE_USER);
    session.connectWithPassword(ansible_password);
    
    System.log("✓ Connected to Ansible server");
    System.log("");
    
    // ========================================
    // Step 2: Build Python command
    // ========================================
    System.log("Step 2: Building inventory generation command...");
    
    // Escape special characters in password for shell
    var escapedPassword = oneviewPassword.replace(/'/g, "'\\''");
    
    // Build command
    var cmd = PYTHON_BIN + " " + PYTHON_SCRIPT;
    cmd += " --oneview-host " + oneviewHost;
    cmd += " --oneview-user '" + oneviewUsername + "'";
    cmd += " --oneview-password '" + escapedPassword + "'";
    cmd += " --oneview-version " + oneviewVersion;
    
    if (useLocalAccount) {
        cmd += " --local-account";
    }
    
    // Redirect output to log file
    cmd += " 2>&1 | tee " + logFile;
    
    System.log("Command built (password hidden)");
    System.log("");
    
    // ========================================
    // Step 3: Execute inventory generation
    // ========================================
    System.log("Step 3: Generating OneView inventory...");
    System.log("This may take 1-2 minutes depending on server count...");
    System.log("");
    
    var result = session.executeCommand(cmd, true);
    
    System.log("--- Execution Output ---");
    System.log(result);
    System.log("--- End Output ---");
    System.log("");
    
    // ========================================
    // Step 4: Parse results
    // ========================================
    System.log("Step 4: Parsing results...");
    
    // Check for success
    if (result.indexOf("SUCCESS") === -1) {
        session.disconnect();
        executionStatus = "FAILED";
        throw new Error("Inventory generation failed. Check log: " + logFile);
    }
    
    // Extract inventory path from output
    var inventoryMatch = result.match(/Instance Directory: (.+)/);
    if (inventoryMatch && inventoryMatch[1]) {
        var instanceDir = inventoryMatch[1].trim();
        inventoryPath = instanceDir + "/inventory";
        System.log("✓ Inventory Path: " + inventoryPath);
    } else {
        inventoryPath = "/home/ansible/inventories/oneview/" + oneviewShort + "_latest/inventory";
        System.log("! Using default inventory path: " + inventoryPath);
    }
    
    // Set log path
    inventoryLog = logFile;
    System.log("✓ Log File: " + inventoryLog);
    
    System.log("");
    
    // ========================================
    // Step 5: Verify inventory file exists
    // ========================================
    System.log("Step 5: Verifying inventory file...");
    
    var verifyCmd = "test -f " + inventoryPath + " && echo 'EXISTS' || echo 'NOT_FOUND'";
    var verifyResult = session.executeCommand(verifyCmd, true);
    
    if (verifyResult.indexOf("NOT_FOUND") !== -1) {
        session.disconnect();
        executionStatus = "FAILED";
        throw new Error("Inventory file not found at: " + inventoryPath);
    }
    
    // Get file details
    var lsCmd = "ls -lh " + inventoryPath + " && echo '---' && ls -lh " + inventoryPath.replace('/inventory', '') + " | head -10";
    var lsResult = session.executeCommand(lsCmd, true);
    System.log(lsResult);
    System.log("");
    
    // ========================================
    // Step 6: Display statistics
    // ========================================
    System.log("Step 6: Extracting statistics...");
    
    var statsCmd = "cat " + logFile + " | grep -A 15 'Server Statistics'";
    var statsResult = session.executeCommand(statsCmd, true);
    System.log(statsResult);
    System.log("");
    
    // ========================================
    // Step 7: Disconnect
    // ========================================
    System.log("Step 7: Disconnecting from Ansible server...");
    session.disconnect();
    System.log("✓ Disconnected");
    System.log("");
    
    // ========================================
    // Final Summary
    // ========================================
    executionStatus = "SUCCESS";
    
    System.log("========================================");
    System.log("✓✓✓ INVENTORY GENERATION COMPLETE ✓✓✓");
    System.log("========================================");
    System.log("OneView: " + oneviewHost);
    System.log("Inventory Path: " + inventoryPath);
    System.log("Log File: " + inventoryLog);
    System.log("");
    System.log("Structure:");
    System.log("  " + inventoryPath.replace('/inventory', '') + "/");
    System.log("  ├── inventory          (INI format)");
    System.log("  ├── group_vars/");
    System.log("  │   ├── all.yml");
    System.log("  │   └── <group>.yml");
    System.log("  └── host_vars/");
    System.log("      └── <host>.yml");
    System.log("");
    System.log("Usage:");
    System.log("  ansible all -i " + inventoryPath + " --list-hosts");
    System.log("  ansible-playbook -i " + inventoryPath + " playbook.yml");
    System.log("");
    System.log("View statistics:");
    System.log("  cat " + inventoryLog);
    System.log("========================================");
    
} catch (error) {
    System.error("========================================");
    System.error("✗✗✗ ERROR ✗✗✗");
    System.error("========================================");
    System.error("Error: " + error.message);
    System.error("Stack: " + error.stack);
    
    if (typeof inventoryLog !== 'undefined' && inventoryLog != "") {
        System.error("");
        System.error("Check log file for details:");
        System.error("  cat " + inventoryLog);
    }
    
    System.error("========================================");
    
    // Ensure session is closed
    try {
        if (session) {
            session.disconnect();
        }
    } catch (disconnectError) {
        System.error("Failed to disconnect: " + disconnectError);
    }
    
    executionStatus = "FAILED";
    throw error;
}

// ========================================
// Workflow Complete
// ========================================