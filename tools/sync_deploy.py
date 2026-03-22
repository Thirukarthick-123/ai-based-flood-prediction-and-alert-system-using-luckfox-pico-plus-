import sys
import re

# This script synchronizes the local Python files into the deploy.sh script.
# It maintains the user's manual structure (mirror links, improved dependency logic)
# while injecting the latest local code.

def read_file(path):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return f.read()
    except Exception as e:
        print(f"Error reading {path}: {e}")
        sys.exit(1)

def replace_block(text, start_marker, end_marker, new_content):
    pattern = re.compile(re.escape(start_marker) + r'.*?' + re.escape(end_marker), re.DOTALL)
    replacement = start_marker + '\n' + new_content + ('' if new_content.endswith('\n') else '\n') + end_marker
    if not pattern.search(text):
        print(f"Warning: Could not find block {start_marker}")
        return text
    return pattern.sub(lambda m: replacement, text)

# 1. Read local files
config_py = read_file('config.py')
hardware_py = read_file('hardware.py')
app_py = read_file('app.py')
network_py = read_file('network.py')
test_pins_py = read_file('test_pins.py')

# 2. Read deploy.sh
deploy_content = read_file('deploy.sh')

# 3. Synchronize blocks
deploy_content = replace_block(deploy_content, "cat > /userdata/flood/config.py << 'CONFIGEOF'", "CONFIGEOF", config_py)
deploy_content = replace_block(deploy_content, "cat > /userdata/flood/hardware.py << 'HWEOF'", "HWEOF", hardware_py)
deploy_content = replace_block(deploy_content, "cat > /userdata/flood/app.py << 'APPEOF'", "APPEOF", app_py)
deploy_content = replace_block(deploy_content, "cat > /userdata/flood/network.py << 'NETWORKEOF'", "NETWORKEOF", network_py)
deploy_content = replace_block(deploy_content, "cat > /userdata/flood/test_pins.py << 'TESTPINSEOF'", "TESTPINSEOF", test_pins_py)

# 4. Write back to deploy.sh
try:
    with open('deploy.sh', 'w', encoding='utf-8', newline='\n') as f:
        f.write(deploy_content)
    print("deploy.sh successfully updated with latest python files while preserving deployment logic!")
except Exception as e:
    print(f"Error writing deploy.sh: {e}")
    sys.exit(1)
