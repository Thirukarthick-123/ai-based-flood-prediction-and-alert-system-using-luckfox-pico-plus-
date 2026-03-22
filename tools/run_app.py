import paramiko
import time
import sys

def main():
    host = "192.168.100.22"
    user = "root"
    password = "luckfox"
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    try:
        print(f"Connecting to {host}...")
        ssh.connect(host, username=user, password=password, timeout=10)
        print("Connected! Running app...")
        
        # Kill existing if any
        ssh.exec_command("pkill -f app.py")
        time.sleep(1)
        
        # Run with unbuffered output
        cmd = "PYTHONUNBUFFERED=1 PYTHONPATH=/userdata/packages python3 /userdata/flood/app.py"
        stdin, stdout, stderr = ssh.exec_command(cmd)
        
        # Read output in real-time
        while True:
            line = stdout.readline()
            if not line:
                break
            print(f"BOARD: {line.strip()}")
            # If we see the banner or a specific log, we know it's working
            if "PRE-FLIGHT" in line:
                print("SUCCESS: App started and banner reached.")
            
        # Check errors
        err = stderr.read().decode().strip()
        if err:
            print(f"BOARD ERROR: {err}")
            
    except Exception as e:
        print(f"Local Error: {e}")
    finally:
        ssh.close()

if __name__ == "__main__":
    main()
