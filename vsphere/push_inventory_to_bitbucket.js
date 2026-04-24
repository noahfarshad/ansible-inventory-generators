/**
 * vRO Java Scriptable Task: Push Ansible Inventory to Bitbucket by Noah Farshad
 * 
 * This task connects to the Ansible server via SSH and performs git operations
 * to push a generated vSphere inventory to the Bitbucket repository.
 * 
 * Inputs:
 *   vCenter (VC:SdkConnection) - vCenter connection object
 *   ansibleHost (string) - Ansible server hostname/IP (e.g., "ansible.example.com")
 *   ansibleUsername (string) - SSH username for Ansible server
 *   ansible_password (SecureString) - SSH password for Ansible server
 *   bitbucketToken (SecureString) - Bitbucket API token
 *   bitbucketRepoUrl (string) - Repository URL (default: "github.com/noahfarshad/scm/hsia/vmware-automation-ansible.git")
 * 
 * Outputs:
 *   result (string) - Success or error message
 *   changesPushed (boolean) - Whether changes were actually pushed
 */

// Validate inputs
if (!vCenter) {
    throw "vCenter connection is required";
}
if (!ansibleHost) {
    throw "Ansible server host is required";
}
if (!ansibleUsername) {
    throw "Ansible SSH username is required";
}
if (!ansible_password) {
    throw "Ansible SSH password is required";
}
if (!bitbucketToken) {
    throw "Bitbucket API token is required";
}

// Extract vCenter name from connection object
var vcenterName;
try {
    // Try to get the name from the connection object
    // This could be vCenter.name or vCenter.host depending on your vRO version
    var fullHostname = vCenter.name || vCenter.host;
    
    if (!fullHostname) {
        throw "Could not extract hostname from vCenter connection";
    }
    
    System.log("Raw vCenter value: " + fullHostname);
    
    // Handle different formats:
    // - "mgmt-vcenter-tx01.example.com" (simple hostname)
    // - "https://mgmt-vcenter-tx01.example.com:443/sdk" (SDK URL)
    
    // Remove protocol if present (https://)
    var hostname = fullHostname.replace(/^https?:\/\//, '');
    
    // Remove port and path if present (:443/sdk)
    hostname = hostname.split(':')[0].split('/')[0];
    
    // Extract short name (e.g., "esxq-wvc2" from "wkld-vcenter-tx02.example.com")
    vcenterName = hostname.split('.')[0];
    
    System.log("Extracted vCenter name: " + vcenterName + " (from: " + fullHostname + ")");
    
    if (!vcenterName || vcenterName.length === 0) {
        throw "Extracted vCenter name is empty";
    }
    
} catch (error) {
    throw "Failed to extract vCenter name from connection: " + error;
}

// Create SSH session to Ansible server
var sshSession = null;
try {
    System.log("Creating SSH session to Ansible server: " + ansibleHost);
    sshSession = new SSHSession(ansibleHost, ansibleUsername);
    sshSession.connectWithPassword(ansible_password);
    System.log("SSH session established successfully");
} catch (error) {
    throw "Failed to create SSH session to Ansible server: " + error;
}

// Set default repo URL if not provided
if (!bitbucketRepoUrl) {
    bitbucketRepoUrl = "github.com/noahfarshad/scm/hsia/vmware-automation-ansible.git";
}

// Configuration
var tmpDir = "/home/ansible/tmp";
var repoName = "vmware-automation-ansible";
var repoPath = tmpDir + "/" + repoName;
var inventorySourcePath = "/home/ansible/inventories/vsphere/" + vcenterName;
var inventoryDestPath = "playbooks/inventories/Dev/" + vcenterName;

// Build authenticated git URL using Bitbucket API token
// Format: https://x-token-auth:{token}@bitbucket.domain.com/scm/project/repo.git
var gitUrl = "https://x-token-auth:" + bitbucketToken + "@" + bitbucketRepoUrl;

System.log("Starting Bitbucket push process for vCenter: " + vcenterName);

try {
    // Step 1: Clean up any existing temp directory
    System.log("Cleaning up temporary directory...");
    var cleanupCmd = "rm -rf " + repoPath;
    var cleanupResult = sshSession.executeCommand(cleanupCmd, true);
    System.log("Cleanup result: " + cleanupResult);
    
    // Step 2: Ensure tmp directory exists
    System.log("Ensuring tmp directory exists...");
    var mkdirCmd = "mkdir -p " + tmpDir;
    var mkdirResult = sshSession.executeCommand(mkdirCmd, true);
    
    // Step 3: Disable SSL verification for internal Bitbucket server
    System.log("Configuring git to skip SSL verification for internal server...");
    var gitSslCmd = "git config --global http.sslVerify false";
    sshSession.executeCommand(gitSslCmd, true);
    
    // Step 4: Clone the repository
    System.log("Cloning repository from Bitbucket...");
    var cloneCmd = "cd " + tmpDir + " && git clone " + gitUrl + " 2>&1";
    var cloneResult = sshSession.executeCommand(cloneCmd, true);
    System.log("Clone result: " + cloneResult);
    
    if (cloneResult.indexOf("fatal:") !== -1 || cloneResult.indexOf("error:") !== -1) {
        throw "Failed to clone repository: " + cloneResult;
    }
    
    // Step 5: Configure git user (required for commits)
    System.log("Configuring git user...");
    var gitConfigUserCmd = "cd " + repoPath + " && git config user.email 'ansible-automation@example.com'";
    sshSession.executeCommand(gitConfigUserCmd, true);
    var gitConfigNameCmd = "cd " + repoPath + " && git config user.name 'Ansible Automation'";
    sshSession.executeCommand(gitConfigNameCmd, true);
    
    // Step 6: Ensure destination directory exists in repo
    System.log("Creating destination directory in repo...");
    var mkdirDestCmd = "mkdir -p " + repoPath + "/" + inventoryDestPath;
    sshSession.executeCommand(mkdirDestCmd, true);
    
    // Step 7: Copy inventory files to repo
    System.log("Copying inventory files from " + inventorySourcePath + " to repo...");
    var copyCmd = "cp -r " + inventorySourcePath + "/* " + repoPath + "/" + inventoryDestPath + "/ 2>&1";
    var copyResult = sshSession.executeCommand(copyCmd, true);
    System.log("Copy result: " + copyResult);
    
    if (copyResult.indexOf("cannot stat") !== -1 || copyResult.indexOf("No such file") !== -1) {
        throw "Failed to copy inventory files. Source path may not exist: " + inventorySourcePath;
    }
    
    // Step 8: Add all changes
    System.log("Adding changes to git...");
    var gitAddCmd = "cd " + repoPath + " && git add . 2>&1";
    var gitAddResult = sshSession.executeCommand(gitAddCmd, true);
    System.log("Git add result: " + gitAddResult);
    
    // Step 9: Check if there are changes to commit
    System.log("Checking for changes...");
    var gitStatusCmd = "cd " + repoPath + " && git diff --cached --quiet; echo $?";
    var gitStatusResult = sshSession.executeCommand(gitStatusCmd, true).trim();
    
    var changesPushed = false;
    
    if (gitStatusResult !== "0") {
        // There are changes to commit
        System.log("Changes detected. Committing and pushing...");
        
        // Get current timestamp for commit message
        var timestampCmd = "date '+%Y-%m-%d %H:%M:%S'";
        var timestamp = sshSession.executeCommand(timestampCmd, true).trim();
        
        // Commit changes
        var commitMessage = "Update " + vcenterName + " inventory - " + timestamp;
        var gitCommitCmd = "cd " + repoPath + " && git commit -m '" + commitMessage + "' 2>&1";
        var gitCommitResult = sshSession.executeCommand(gitCommitCmd, true);
        System.log("Git commit result: " + gitCommitResult);
        
        if (gitCommitResult.indexOf("nothing to commit") === -1) {
            // Push changes
            System.log("Pushing changes to Bitbucket...");
            var gitPushCmd = "cd " + repoPath + " && git push origin master 2>&1";
            var gitPushResult = sshSession.executeCommand(gitPushCmd, true);
            System.log("Git push result: " + gitPushResult);
            
            if (gitPushResult.indexOf("fatal:") !== -1 || gitPushResult.indexOf("error:") !== -1) {
                throw "Failed to push to repository: " + gitPushResult;
            }
            
            changesPushed = true;
            System.log("Successfully pushed inventory changes to Bitbucket");
        }
    } else {
        System.log("No changes detected in inventory. Nothing to push.");
    }
    
    // Step 10: Cleanup - remove the cloned repository
    System.log("Cleaning up cloned repository...");
    var finalCleanupCmd = "rm -rf " + repoPath;
    sshSession.executeCommand(finalCleanupCmd, true);
    
    // Set outputs
    result = changesPushed ? 
        "Successfully pushed " + vcenterName + " inventory to Bitbucket" : 
        "No changes detected - inventory already up to date";
    
    System.log("Bitbucket push process completed successfully");
    System.log("Result: " + result);
    
} catch (error) {
    // Cleanup on error
    System.error("Error during Bitbucket push: " + error);
    try {
        var errorCleanupCmd = "rm -rf " + repoPath;
        sshSession.executeCommand(errorCleanupCmd, true);
    } catch (cleanupError) {
        System.warn("Failed to cleanup after error: " + cleanupError);
    }
    
    result = "Error: " + error;
    changesPushed = false;
    throw "Failed to push inventory to Bitbucket: " + error;
} finally {
    // Always close SSH session
    if (sshSession) {
        try {
            System.log("Closing SSH session...");
            sshSession.disconnect();
            System.log("SSH session closed");
        } catch (disconnectError) {
            System.warn("Failed to disconnect SSH session: " + disconnectError);
        }
    }
}