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
        print("Connected!")

        # 1. Kill everything
        print("Cleaning up old processes...")
        ssh.exec_command("pkill -9 python3; pkill -9 mosquitto; sleep 1")
        
        # 2. Start mosquitto
        print("Starting mosquitto...")
        ssh.exec_command("mosquitto -d -p 1884")
        time.sleep(1)

        # 3. Running app
        print("Launching Flood Detection System...")
        cmd = "PYTHONUNBUFFERED=1 PYTHONPATH=/userdata/packages python3 /userdata/flood/app.py"
        stdin, stdout, stderr = ssh.exec_command(cmd)
        
        # 4. Stream output
        print("--- APP OUTPUT START ---")
        while True:
            line = stdout.readline()
            if not line:
                break
            print(f"B: {line.strip()}")
            
            # Check for specific success/error tags
            if "PRE-FLIGHT" in line:
                print(">> Banner reached. Hardware initialization complete.")
            if "RKNN" in line and "ERROR" in line:
                print(">> RKNN ERROR detected.")
            if "Main loop error" in line:
                print(">> CRITICAL RUNTIME ERROR.")
                break
                
        # Also check stderr
        err = stderr.read().decode()
        if err:
            print("--- STDERR ---")
            print(err)
            
    except Exception as e:
        print(f"Local Error: {e}")
    finally:
        ssh.close()
        print("--- APP OUTPUT END ---")

if __name__ == "__main__":
    main()
