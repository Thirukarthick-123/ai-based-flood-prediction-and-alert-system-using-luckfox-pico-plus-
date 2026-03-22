import os

def main():
    files = {
        "config.py": "/userdata/flood/config.py",
        "hardware.py": "/userdata/flood/hardware.py",
        "network.py": "/userdata/flood/network.py",
        "app.py": "/userdata/flood/app.py",
        "inference.py": "/userdata/flood/inference.py",
        "test_pins.py": "/userdata/flood/test_pins.py"
    }
    
    header = """#!/bin/sh
# ──────────────────────────────────────────────────────────────
#  Flood Detection System — Clean Deploy v8 (Synchronized)
#  USB-RNDIS auto-network + Built-in MQTT (no paho needed)
#  Paste this ENTIRE block into the Luckfox SSH/serial terminal.
# ──────────────────────────────────────────────────────────────

set -e

echo ""
echo "======================================"
echo "  FLOOD SYSTEM — CLEAN DEPLOY v8"
echo "======================================"

# Note: We are targeting /userdata because / is often read-only
echo "▸ Preparing /userdata/flood ..."
mkdir -p /userdata/flood
mkdir -p /userdata/model
mkdir -p /userdata/packages
echo "  OK directories ready"

if [ ! -f "/userdata/model/luckfox_final.rknn" ]; then
    echo "  !! WARNING: Model file /userdata/model/luckfox_final.rknn is MISSING."
    echo "  !! Please upload your .rknn model to this path to enable AI."
fi

echo "▸ Setting up USB-RNDIS network ..."
RNDIS_IF=""
for iface in usb0 eth0 eth1; do
    if ip link show "$iface" > /dev/null 2>&1; then
        RNDIS_IF="$iface"
        break
    fi
done

if [ -n "$RNDIS_IF" ]; then
    echo "  Found interface: $RNDIS_IF"
    ip link set "$RNDIS_IF" up 2>/dev/null || true
    CURRENT_IP=$(ip -4 addr show "$RNDIS_IF" 2>/dev/null | grep -o 'inet [0-9.]*' | head -1 | awk '{print $2}')
    if [ -z "$CURRENT_IP" ]; then
        ip addr add 192.168.100.22/24 dev "$RNDIS_IF" 2>/dev/null || true
        echo "  Assigned IP 192.168.100.22 to $RNDIS_IF"
    else
        echo "  Already has IP: $CURRENT_IP"
    fi
    ip route del default 2>/dev/null || true
    ip route add default via 192.168.100.1 2>/dev/null || true
    echo "  Default route -> 192.168.100.1"
else
    echo "  !! No USB-RNDIS interface found (usb0/eth0/eth1)"
fi

echo "▸ Installing periphery into /userdata/packages ..."
pip3 install python-periphery -t /userdata/packages 2>/dev/null || true

"""

    footer = """
echo "▸ Making files executable ..."
chmod +x /userdata/flood/*.py

echo "▸ Terminating existing flood processes ..."
pkill -f "python3 /userdata/flood/app.py" 2>/dev/null || true
pkill -f flood 2>/dev/null || true

echo "======================================"
echo "  DEPLOY COMPLETE!"
echo "  Run this command to test the code:"
echo "     PYTHONPATH=/userdata/packages python3 /userdata/flood/app.py"
echo "======================================"
"""

    with open("deploy.sh", "w", encoding="utf-8") as f_out:
        f_out.write(header)
        for i, (fname, target) in enumerate(files.items()):
            if os.path.exists(fname):
                with open(fname, "r", encoding="utf-8") as f_in:
                    content = f_in.read()
                f_out.write(f"# {'═'*40}\n")
                f_out.write(f"#  {i+1}/{len(files)}  {fname}\n")
                f_out.write(f"# {'═'*40}\n")
                f_out.write(f"cat > {target} << 'EOF'\n")
                f_out.write(content)
                if not content.endswith("\n"): f_out.write("\n")
                f_out.write("EOF\n\n")
                f_out.write(f"echo '  OK {fname}'\n\n")
        f_out.write(footer)

if __name__ == "__main__":
    main()
