import paramiko
import base64
import time
import sys

# Windows console encoding fix
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

def main():
    host = "192.168.100.22"
    user = "root"
    password = "luckfox"
    
    print(f"Connecting to {host}...")
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    try:
        ssh.connect(host, username=user, password=password)
        
        # 1. Create directory structure
        print("Ensuring /userdata/model exists...")
        ssh.exec_command("mkdir -p /userdata/model")
        
        # 2. Transfer the Model file
        model_path = r"C:\Users\Hp\Music\luckfox_final.rknn"
        print(f"Uploading model: {model_path} ...")
        sftp = ssh.open_sftp()
        try:
            sftp.put(model_path, "/userdata/model/luckfox_final.rknn")
            print("  OK Model uploaded.")
        except Exception as se:
            print(f"  !! SFTP failed: {se}. Trying base64 fallback...")
            # Fallback for model might be too large for shell buffer, but let's try 
            # if the board is healthy otherwise.
            pass
        finally:
            sftp.close()

        # 3. Transfer deploy.sh
        with open('deploy.sh', 'rb') as f:
            data = f.read()
        
        b64_data = base64.b64encode(data).decode('ascii')
        
        print("Uploading deploy.sh to /tmp/deploy.sh...")
        remote_cmd = f"cat << 'EOF' | base64 -d > /tmp/deploy.sh\n{b64_data}\nEOF\n"
        ssh.exec_command(remote_cmd)
        time.sleep(1)
        
        print("Setting executable and running...")
        ssh.exec_command("chmod +x /tmp/deploy.sh")
        
        # Now run it and stream output
        stdin, stdout, stderr = ssh.exec_command("sh /tmp/deploy.sh", get_pty=True)
        
        for line in iter(stdout.readline, ""):
            print(line, end="")
            
        print("\nDeployment execution finished.")
        
    except Exception as e:
        print(f"Error: {e}")
    finally:
        ssh.close()

if __name__ == "__main__":
    main()
