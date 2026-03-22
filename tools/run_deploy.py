import paramiko
import sys

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
try:
    ssh.connect("192.168.100.22", username="root", password="luckfox")
    print("Connected. Running deploy.sh...")
    stdin, stdout, stderr = ssh.exec_command("sh /tmp/deploy.sh", get_pty=True)
    
    for line in iter(stdout.readline, ""):
        print(line, end="")
        
    exit_status = stdout.channel.recv_exit_status()
    print(f"\nExited with status: {exit_status}")
    
except Exception as e:
    print(f"Error: {e}")
finally:
    ssh.close()
