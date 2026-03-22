import paramiko
import sys
import os
import getpass
import base64
import time

HOST = "192.168.100.22"
USER = "root"
FILE_TO_SEND = "deploy.sh"
REMOTE_PATH = "/tmp/deploy.sh"

ZIP_TO_SEND = "packages.zip"
REMOTE_ZIP_PATH = "/tmp/packages.zip"

def main():
    print(f"--- Luckfox SSH Deployer ---")
    if not os.path.exists(FILE_TO_SEND):
        print(f"Error: {FILE_TO_SEND} not found in current directory.")
        return

    password = getpass.getpass(f"Enter password for {USER}@{HOST}: ")

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    try:
        print(f"\n1. Connecting to {HOST}...")
        ssh.connect(HOST, username=USER, password=password, timeout=10)
        
        print("2. Preparing Userdata partition...")
        # Make sure the tmp directory is ready and writable
        stdin, stdout, stderr = ssh.exec_command("echo 'Skipping mkdir, using /tmp/'")
        stdout.read()
        
        print(f"3. Uploading {FILE_TO_SEND} (via base64 stream)...")
        with open(FILE_TO_SEND, "rb") as f:
            file_data = f.read()
        
        b64_data = base64.b64encode(file_data).decode('ascii')
        command = f"base64 -d > {REMOTE_PATH}"
        stdin, stdout, stderr = ssh.exec_command(command)
        stdin.write(b64_data)
        stdin.close()
        exit_status = stdout.channel.recv_exit_status()
        if exit_status != 0:
            err = stderr.read().decode().strip()
            print(f"Upload failed with status {exit_status}: {err}")
            return
            
        if os.path.exists(ZIP_TO_SEND):
            print(f"4. Uploading {ZIP_TO_SEND} (via chunked base64 stream to prevent SSH hang)...")
            zip_size = os.path.getsize(ZIP_TO_SEND)
            command = f"base64 -d > {REMOTE_ZIP_PATH}"
            stdin, stdout, stderr = ssh.exec_command(command)
            
            with open(ZIP_TO_SEND, "rb") as f:
                uploaded = 0
                while True:
                    chunk = f.read(4096)  # Tiny 4KB chunks
                    if not chunk:
                        break
                    b64_chunk = base64.b64encode(chunk).decode('ascii')
                    stdin.write(b64_chunk)
                    uploaded += len(chunk)
                    
                    if uploaded % (1024 * 1024) <= 4096: # Print every MB
                         print(f"   [{uploaded / 1024 / 1024:.1f} MB / {zip_size / 1024 / 1024:.1f} MB uploaded]")
                    time.sleep(0.01) # Sleep slightly to let board buffer drain

            stdin.close()
            exit_status = stdout.channel.recv_exit_status()
            if exit_status != 0:
                print(f"Zip Upload failed: {stderr.read().decode().strip()}")
            else:
                print("   [Zip Upload Complete]")
        
        print("5. Making executable...")
        ssh.exec_command(f"chmod +x {REMOTE_PATH}")

        print("\nSUCCESS! The file has been deployed.")
        print("You can now SSH into the board and run:")
        print("  sh /tmp/deploy.sh")

        
    except Exception as e:
        print(f"\nFailed: {e}")
    finally:
        ssh.close()

if __name__ == "__main__":
    main()
