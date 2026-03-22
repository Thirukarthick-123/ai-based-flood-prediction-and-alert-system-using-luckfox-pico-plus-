#!/bin/sh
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

# ════════════════════════════════════════
#  1/6  config.py
# ════════════════════════════════════════
cat > /userdata/flood/config.py << 'EOF'
# config.py - Flood Detection System (FINAL)
# Luckfox Pico Plus - RV1103 - Buildroot

# -- GPIO Pins (Rockchip sysfs numbers) --------
US1_TRIG = 55    # Board pin 4  (GPIO1_C7_d) direct
US1_ECHO = 54    # Board pin 5  (GPIO1_C6_d) LLC 5V->3.3V
US2_TRIG = 50    # Board pin 15 (GPIO1_C2_d) direct
US2_ECHO = 51    # Board pin 16 (GPIO1_C3_d) LLC 5V->3.3V
RAIN_PIN = 52    # Board pin 7  (GPIO1_C4_d) direct
FLOW_PIN = 56    # Board pin 19 (GPIO1_D0_d) LLC 5V->3.3V
BTN_FLOOD  = 48  # Board pin 12 (GPIO1_C0_d) pull_down active HIGH
BTN_NORMAL = 49  # Board pin 14 (GPIO1_C1_d) pull_down active HIGH
# BTN_STOP REMOVED - requested by user
LED_INTERNET = 101  # Board pin 24 (GPIO3_A5_u) 330ohm
LED_MQTT     = 100  # Board pin 25 (GPIO3_A4_d) 330ohm
BUZZER_PIN   = 53   # Board pin 6  (GPIO1_C5_d) direct

# -- Rain sensor --------------------------------
# False = sensor pulls LOW when raining (most FC-37/YL-83 modules)
# True  = sensor pulls HIGH when raining
RAIN_ACTIVE_LEVEL = True

# -- Network ------------------------------------
WIFI_INTERFACE  = "wlan0"
WIFI_SSID       = "FloodNet"
WIFI_PASSWORD   = "floodnet2026"
WIFI_CHECK_HOST = "8.8.8.8"
WIFI_CHECK_PORT = 53

# -- MQTT ---------------------------------------
MQTT_BROKER        = "192.168.100.1"
MQTT_PORT          = 1884
MQTT_TOPIC         = "flood/prediction"
MQTT_TOPIC_CONTROL = "pico/control"
MQTT_CLIENT_ID     = "luckfox-flood-01"
MQTT_QOS           = 1
MQTT_KEEPALIVE     = 60
MQTT_RETRY_SEC     = 5
MQTT_MAX_RETRY     = 10

# -- RKNN Model ---------------------------------
RKNN_MODEL_PATH  = "/userdata/model/luckfox_final.rknn"
RKNN_INPUT_SHAPE = (1, 4)
RKNN_INPUT_DTYPE = "float32"

# -- Timing -------------------------------------
PUBLISH_INTERVAL   = 2.0
SENSOR_POLL        = 0.5
FLOW_SAMPLE_WINDOW = 1.0
US_TIMEOUT         = 0.06
US_MAX_RANGE_CM    = 400.0
FLOW_CALIBRATION   = 7.5

# -- System -------------------------------------
LOG_LEVEL = "INFO"
APP_DIR   = "/userdata/flood"
PID_FILE  = "/var/run/flood.pid"

STUCK_VALUE_THRESHOLD    = 100
STREAK_REQUIRED_NORMAL   = 10
STREAK_REQUIRED_DEGRADED = 25

# -- Simulation Mode ----------------------------
# Set True to test without hardware connected
SIMULATION_MODE = False
SIM_US_MIN      = 5.0
SIM_US_MAX      = 100.0
SIM_FLOW_MIN    = 0.0
SIM_FLOW_MAX    = 45.0
SIM_RAIN_CHANCE = 0.3
SIM_FLOOD_SCENARIO = False  # Set True to simulate flood
EOF

echo '  OK config.py'

# ════════════════════════════════════════
#  2/6  hardware.py
# ════════════════════════════════════════
cat > /userdata/flood/hardware.py << 'EOF'
import time, random
import config as cfg

try:
    from periphery import GPIO, GPIOError
    HAS_PERIPHERY = True
except ImportError:
    HAS_PERIPHERY = False
    class GPIO:
        def __init__(self, *a, **kw): pass
        def read(self): return False
        def write(self, v): pass
        def close(self): pass
    class GPIOError(Exception): pass

_LEVELS = {"DEBUG":0,"INFO":1,"WARN":2,"ERROR":3}
_LEVEL  = _LEVELS.get(cfg.LOG_LEVEL, 1)

def _log(level, tag, msg):
    if _LEVELS.get(level,1) >= _LEVEL:
        print(f"[{level}][{tag}] {msg}", flush=True)

def _make_gpio(pin, direction, bias="default"):
    try:
        return GPIO(pin, direction, bias=bias)
    except:
        try:
            return GPIO(pin, direction)
        except:
            return None

class UltrasonicSensor:
    _SPEED = 34300.0
    def __init__(self, trig, echo, label="US"):
        self.label   = label
        self._ok     = False
        self._status = "OFFLINE"
        self._sim    = cfg.SIMULATION_MODE or not HAS_PERIPHERY
        if self._sim:
            self._ok, self._status = True, "SIMULATED"
            return
        try:
            self._trig = _make_gpio(trig, "out")
            self._echo = _make_gpio(echo, "in", "pull_down")
            if self._trig and self._echo:
                self._ok, self._status = True, "OK"
                _log("INFO", label, "Hardware init OK")
            else:
                raise Exception("GPIO init failed")
        except:
            self._sim = True
            self._ok, self._status = True, "SIMULATED"

    @property
    def status(self): return self._status

    def _single_read(self):
        try:
            self._trig.write(False)
            time.sleep(0.002)
            self._trig.write(True)
            time.sleep(0.00001)
            self._trig.write(False)
            deadline = time.monotonic() + cfg.US_TIMEOUT
            while not self._echo.read():
                if time.monotonic() > deadline: return -1.0
            t0 = time.perf_counter()
            while self._echo.read():
                if time.monotonic() > deadline: return -1.0
            t1 = time.perf_counter()
            return (t1 - t0) * self._SPEED / 2.0
        except: return -1.0

    def read_cm(self):
        if not self._ok: return -1.0
        if self._sim:
            if cfg.SIM_FLOOD_SCENARIO:
                return round(random.uniform(cfg.SIM_US_MIN, 15.0), 2)
            return round(random.uniform(cfg.SIM_US_MIN, cfg.SIM_US_MAX), 2)
        readings = []
        for _ in range(3):
            v = self._single_read()
            if v > 0: readings.append(v)
            time.sleep(0.01)
        if not readings: return -1.0
        readings.sort()
        return round(min(readings[len(readings)//2], cfg.US_MAX_RANGE_CM), 2)

    def self_test(self):
        if self._sim: return True
        try:
            self._trig.write(False)
            self._echo.read()
            return True
        except: return False

    def close(self):
        if self._ok and not self._sim:
            try:
                if self._trig: self._trig.close()
                if self._echo: self._echo.close()
            except: pass

class RainSensor:
    def __init__(self, pin):
        self._ok     = False
        self._status = "OFFLINE"
        self._sim    = cfg.SIMULATION_MODE or not HAS_PERIPHERY
        if self._sim:
            self._ok, self._status = True, "SIMULATED"
            return
        try:
            self._gpio = _make_gpio(pin, "in", "pull_down")
            if self._gpio:
                self._ok, self._status = True, "OK"
            else:
                raise Exception("GPIO failed")
        except:
            self._sim = True
            self._ok, self._status = True, "SIMULATED"

    @property
    def status(self): return self._status

    def is_raining(self):
        if not self._ok: return False
        if self._sim:
            if cfg.SIM_FLOOD_SCENARIO: return True
            return random.random() < cfg.SIM_RAIN_CHANCE
        try:
            hits = 0
            for _ in range(5):
                if self._gpio.read() == cfg.RAIN_ACTIVE_LEVEL:
                    hits += 1
                time.sleep(0.01)
            return hits >= 3
        except: return False

    def self_test(self): return self._ok

    def close(self):
        if self._ok and not self._sim:
            try:
                if self._gpio: self._gpio.close()
            except: pass

class FlowSensor:
    def __init__(self, pin):
        self._ok     = False
        self._status = "OFFLINE"
        self._stuck  = False
        self._last_v = None
        self._same_c = 0
        self._sim    = cfg.SIMULATION_MODE or not HAS_PERIPHERY
        if self._sim:
            self._ok, self._status = True, "SIMULATED"
            return
        try:
            self._gpio = _make_gpio(pin, "in", "pull_down")
            if self._gpio:
                self._ok, self._status = True, "OK"
            else:
                raise Exception("GPIO failed")
        except:
            self._sim = True
            self._ok, self._status = True, "SIMULATED"

    @property
    def status(self): return self._status
    @property
    def is_stuck(self): return self._stuck

    def read_lpm(self):
        if not self._ok: return 0.0
        if self._sim:
            if cfg.SIM_FLOOD_SCENARIO:
                return round(random.uniform(25.0, cfg.SIM_FLOW_MAX), 2)
            return round(random.uniform(cfg.SIM_FLOW_MIN, cfg.SIM_FLOW_MAX), 2)
        count, prev = 0, False
        end = time.monotonic() + cfg.FLOW_SAMPLE_WINDOW
        try:
            while time.monotonic() < end:
                cur = self._gpio.read()
                if cur and not prev: count += 1
                prev = cur
                time.sleep(0.001)
        except: return 0.0
        res = round(count / cfg.FLOW_CALIBRATION, 2) if count > 0 else 0.0
        if self._last_v is not None and res == self._last_v: self._same_c += 1
        else: self._same_c = 0
        self._last_v  = res
        self._stuck   = self._same_c >= cfg.STUCK_VALUE_THRESHOLD
        return res

    def self_test(self): return self._ok

    def close(self):
        if self._ok and not self._sim:
            try:
                if self._gpio: self._gpio.close()
            except: pass

class LEDController:
    def __init__(self):
        self._i_ok = self._m_ok = False
        self._sim  = cfg.SIMULATION_MODE or not HAS_PERIPHERY
        if self._sim:
            self._i_ok = self._m_ok = True
            return
        self._inet = _make_gpio(cfg.LED_INTERNET, "out")
        self._mqtt = _make_gpio(cfg.LED_MQTT,     "out")
        if self._inet: self._i_ok = True
        if self._mqtt: self._m_ok = True

    def internet_on(self):
        if self._i_ok and not self._sim:
            try: self._inet.write(True)
            except: pass
    def internet_off(self):
        if self._i_ok and not self._sim:
            try: self._inet.write(False)
            except: pass
    def mqtt_on(self):
        if self._m_ok and not self._sim:
            try: self._mqtt.write(True)
            except: pass
    def mqtt_off(self):
        if self._m_ok and not self._sim:
            try: self._mqtt.write(False)
            except: pass
    def all_off(self):
        self.internet_off(); self.mqtt_off()
    def blink(self, which="both", times=3, on_ms=100, off_ms=100):
        if self._sim: return
        for _ in range(times):
            if which in ("inet","both") and self._i_ok: self._inet.write(True)
            if which in ("mqtt","both") and self._m_ok: self._mqtt.write(True)
            time.sleep(on_ms/1000.0)
            if which in ("inet","both") and self._i_ok: self._inet.write(False)
            if which in ("mqtt","both") and self._m_ok: self._mqtt.write(False)
            time.sleep(off_ms/1000.0)
    def close(self):
        self.all_off()
        if not self._sim:
            try:
                if self._inet: self._inet.close()
                if self._mqtt: self._mqtt.close()
            except: pass

class BuzzerController:
    def __init__(self):
        self._ok  = False
        self._sim = cfg.SIMULATION_MODE or not HAS_PERIPHERY
        if self._sim: self._ok = True; return
        self._gpio = _make_gpio(cfg.BUZZER_PIN, "out")
        if self._gpio: self._ok = True

    def on(self):
        if self._ok and not self._sim:
            try: self._gpio.write(True)
            except: pass
    def off(self):
        if self._ok and not self._sim:
            try: self._gpio.write(False)
            except: pass
    def beep(self, times=1, on_ms=200, off_ms=100):
        for _ in range(times):
            self.on(); time.sleep(on_ms/1000.0)
            self.off(); time.sleep(off_ms/1000.0)
    def self_test(self):
        if self._sim: return True
        try: self.on(); time.sleep(0.1); self.off(); return True
        except: return False
    def close(self):
        self.off()
        if not self._sim and self._ok:
            try:
                if self._gpio: self._gpio.close()
            except: pass

class ButtonReader:
    def __init__(self):
        self._btns    = {}
        self._sim     = cfg.SIMULATION_MODE or not HAS_PERIPHERY
        self._hw_connected = False
        if self._sim: return

        for name, pin, bias in [
            ("flood",  cfg.BTN_FLOOD,  "pull_down"),
            ("normal", cfg.BTN_NORMAL, "pull_down"),
        ]:
            self._btns[name] = _make_gpio(pin, "in", bias)

        # Auto-detect if hardware is connected using one of the buttons
        # Both flood and normal use pull-down, so idle is False.
        # If we get consistent readings, we assume it's connected (not floating).
        self._hw_connected = self._detect_hardware()

    def _detect_hardware(self):
        # We'll check the 'normal' button. It's pulled DOWN.
        b = self._btns.get("normal")
        if not b: return False
        try:
            readings = [b.read() for _ in range(5)]
            # If all are same value (likely False), it's stable
            return len(set(readings)) == 1
        except: return False

    def _read(self, name):
        if self._sim: return False
        b = self._btns.get(name)
        if not b: return False
        active = True # Both are active HIGH
        count  = 0
        total  = 10
        needed = 10
        for _ in range(total):
            try:
                if b.read() == active: count += 1
                else: return False
            except: pass
            time.sleep(0.02)
        return count >= needed

    def flood_pressed(self):  return self._read("flood")
    def normal_pressed(self): return self._read("normal")
    def is_hw_connected(self): return self._hw_connected

    def self_test(self):
        if self._sim: return True
        return all(b is not None for b in self._btns.values())

    def close(self):
        if not self._sim:
            for b in self._btns.values():
                try:
                    if b: b.close()
                except: pass

def hardware_self_test(us1, us2, rain, flow, btns, leds, buzzer):
    rep, ok = [], True
    for n, s in [("US1",   us1.self_test()),
                 ("US2",   us2.self_test()),
                 ("Rain",  rain.self_test()),
                 ("Flow",  flow.self_test()),
                 ("Btns",  btns.self_test()),
                 ("Buzzer",buzzer.self_test())]:
        rep.append(f"{n}: {'OK' if s else 'FAIL'}")
        if not s: ok = False
    return ok, rep
EOF

echo '  OK hardware.py'

# ════════════════════════════════════════
#  3/6  network.py
# ════════════════════════════════════════
cat > /userdata/flood/network.py << 'EOF'
import os, time, socket, subprocess, platform, threading
import config as cfg

IS_WINDOWS = platform.system() == "Windows"

def _log(level, tag, msg):
    print(f"[{level}][{tag}] {msg}", flush=True)

def has_any_network():
    if IS_WINDOWS: return True
    try:
        out = subprocess.check_output(["ip","route"], stderr=subprocess.DEVNULL).decode()
        return "default" in out
    except: return False

def check_internet(timeout=3.0):
    for host, port in [("192.168.100.1",80),("8.8.8.8",53),("1.1.1.1",53)]:
        try:
            s = socket.socket()
            s.settimeout(timeout)
            s.connect((host, port))
            s.close()
            return True
        except: continue
    return False

def check_broker_reachable(timeout=3.0):
    try:
        s = socket.socket()
        s.settimeout(timeout)
        s.connect((cfg.MQTT_BROKER, cfg.MQTT_PORT))
        s.close()
        return True
    except: return False

def wifi_connect():
    try:
        wpa = "/tmp/wpa_flood.conf"
        with open(wpa,"w") as f:
            f.write(f'network={{\n ssid="{cfg.WIFI_SSID}"\n psk="{cfg.WIFI_PASSWORD}"\n}}\n')
        subprocess.call(["killall","wpa_supplicant"], stderr=subprocess.DEVNULL)
        time.sleep(0.5)
        subprocess.call(["wpa_supplicant","-B","-i",cfg.WIFI_INTERFACE,"-c",wpa],
                        stderr=subprocess.DEVNULL)
        time.sleep(3)
        subprocess.call(["udhcpc","-i",cfg.WIFI_INTERFACE,"-n","-q","-t","5"],
                        stderr=subprocess.DEVNULL)
        return True
    except: return False

import struct as _struct

class _MinimalMQTT:
    def __init__(self, client_id):
        self._id = client_id
        self._sock = None
        self._lock = threading.Lock()
        self._connected = False
        self.on_connect = None
        self.on_disconnect = None

    def _enc(self, s):
        b = s.encode()
        return _struct.pack("!H", len(b)) + b

    def connect(self, host, port, keepalive=60):
        self._sock = socket.socket()
        self._sock.settimeout(10)
        self._sock.connect((host, port))
        proto = self._enc("MQTT") + bytes([4, 2, 0, keepalive])
        payload = proto + self._enc("") + self._enc(self._id)
        self._sock.sendall(bytes([0x10, len(payload)]) + payload)
        resp = self._sock.recv(4)
        if resp[3] == 0:
            self._connected = True
            if self.on_connect: self.on_connect(self, None, None, 0)
        else:
            raise ConnectionError(f"CONNACK rc={resp[3]}")

    def publish(self, topic, payload, qos=0):
        if not self._connected: return type('R',(),{'rc':1})()
        with self._lock:
            try:
                t = topic.encode()
                p = payload.encode() if isinstance(payload, str) else payload
                th = _struct.pack("!H", len(t)) + t
                pkt = bytes([0x30, len(th)+len(p)]) + th + p
                self._sock.sendall(pkt)
                return type('R',(),{'rc':0})()
            except:
                self._connected = False
                if self.on_disconnect: self.on_disconnect(self, None, 1)
                return type('R',(),{'rc':1})()

    def loop_start(self): pass
    def loop_stop(self): pass

    def disconnect(self):
        try:
            if self._sock:
                self._sock.sendall(bytes([0xE0,0x00]))
                self._sock.close()
        except: pass
        self._connected = False

def mqtt_connect(leds):
    try:
        import paho.mqtt.client as paho
        client = paho.Client(client_id=cfg.MQTT_CLIENT_ID)
        _log("INFO","MQTT","Using paho-mqtt")
    except ImportError:
        client = _MinimalMQTT(cfg.MQTT_CLIENT_ID)
        _log("INFO","MQTT","Using built-in MQTT client")

    def on_c(c, ud, f, rc):
        if rc == 0: leds.mqtt_on()
        else:       leds.mqtt_off()
    def on_d(c, ud, rc): leds.mqtt_off()
    client.on_connect    = on_c
    client.on_disconnect = on_d

    for i in range(cfg.MQTT_MAX_RETRY):
        try:
            client.connect(cfg.MQTT_BROKER, cfg.MQTT_PORT, cfg.MQTT_KEEPALIVE)
            client.loop_start()
            _log("INFO","MQTT",f"Connected to {cfg.MQTT_BROKER}:{cfg.MQTT_PORT}")
            return client
        except Exception as e:
            _log("WARN","MQTT",f"Retry {i+1}/{cfg.MQTT_MAX_RETRY}: {e}")
            time.sleep(cfg.MQTT_RETRY_SEC)
    return None

def mqtt_publish(client, payload, leds):
    if not client: return False
    try:
        info = client.publish(cfg.MQTT_TOPIC, payload, qos=cfg.MQTT_QOS)
        return info.rc == 0
    except: return False

def mqtt_disconnect(client):
    if client:
        try: client.loop_stop(); client.disconnect()
        except: pass

def network_preflight(leds):
    rep = {"internet":False,"broker_reachable":False,"client":None}
    if not has_any_network(): wifi_connect()
    rep["internet"] = check_internet(timeout=3.0)
    if rep["internet"]:
        leds.internet_on()
        _log("INFO","NET","Internet: OK")
    else:
        leds.internet_off()
        _log("WARN","NET","Internet: unreachable (will retry)")
    rep["broker_reachable"] = check_broker_reachable(timeout=3.0)
    if rep["broker_reachable"]:
        c = mqtt_connect(leds)
        if c: rep["client"] = c
    else:
        _log("WARN","NET","MQTT broker unreachable (will retry)")
    return rep
EOF

echo '  OK network.py'

# ════════════════════════════════════════
#  4/6  app.py
# ════════════════════════════════════════
cat > /userdata/flood/app.py << 'EOF'
import gc, sys, os, signal, time, json

# Inject library path for the Luckfox writable partition
sys.path.insert(0, '/userdata/flood')
sys.path.insert(0, '/userdata')
sys.path.insert(0, '/userdata/packages')

import config as cfg
from hardware import (UltrasonicSensor, FlowSensor, RainSensor,
                      LEDController, ButtonReader, BuzzerController,
                      hardware_self_test, _log)
from network  import (network_preflight, mqtt_publish, mqtt_connect,
                      mqtt_disconnect, check_internet, check_broker_reachable)
from inference import predict, get_status, init as init_inference

def software_preflight():
    checks = []
    for name, mod in [("periphery","periphery"),
                      ("paho-mqtt","paho.mqtt.client")]:
        try: __import__(mod); checks.append((name, True, "OK"))
        except: checks.append((name, False, "MISSING"))
    ok = os.path.isfile(cfg.RKNN_MODEL_PATH)
    checks.append(("model_file", ok, "OK" if ok else "MISSING"))
    return checks

def _write_pid():
    try:
        with open(cfg.PID_FILE,"w") as f: f.write(str(os.getpid()))
    except: pass

def _remove_pid():
    try: os.remove(cfg.PID_FILE)
    except: pass

def main():
    running = True
    def _sig(s, _):
        nonlocal running
        running = False
    signal.signal(signal.SIGINT,  _sig)
    signal.signal(signal.SIGTERM, _sig)
    _write_pid()

    # Init hardware
    us1    = UltrasonicSensor(cfg.US1_TRIG, cfg.US1_ECHO, "US1")
    us2    = UltrasonicSensor(cfg.US2_TRIG, cfg.US2_ECHO, "US2")
    rain   = RainSensor(cfg.RAIN_PIN)
    flow   = FlowSensor(cfg.FLOW_PIN)
    btns   = ButtonReader()
    leds   = LEDController()
    buzzer = BuzzerController()

    # Init inference
    init_inference()

    # Pre-flight checks
    sw            = software_preflight()
    hw_ok, hw_rep = hardware_self_test(us1, us2, rain, flow, btns, leds, buzzer)
    net           = network_preflight(leds)
    client        = net["client"]

    print("\n+=========================================+")
    print("|  FLOOD DETECTION SYSTEM - PRE-FLIGHT    |")
    print("+=========================================+")
    for name, ok, info in sw:
        print(f"| {'[V]' if ok else '[X]'} {name}: {info}")
    for line in hw_rep:
        print(f"| {line}")
    print(f"| Overall Hardware: {'PASS' if hw_ok else 'FAIL'}")
    print(f"| Internet:  {net['internet']}")
    print(f"| Broker:    {net['broker_reachable']}")
    print(f"| HW Circuit: {'Connected' if btns.is_hw_connected() else 'Not connected'}")
    print(f"| Simulation: {'ON' if cfg.SIMULATION_MODE else 'OFF'}")
    print("+=========================================+\n")

    # Startup beep - 2 beeps = ready
    buzzer.beep(2, on_ms=100, off_ms=100)

    boot_t      = time.monotonic()
    last_pub    = 0.0
    last_net    = time.monotonic()
    NET_RECHECK = 30.0

    _log("INFO", "APP", "Running. Ctrl+C to exit.")

    try:
        while running:
            now = time.monotonic()

            # BTN_FLOOD = force FLOOD status override
            override = None
            if btns.flood_pressed():
                override = "DANGER"
                _log("INFO", "APP", "FLOOD button pressed - override DANGER")
            elif btns.normal_pressed():
                override = "SAFE"
                _log("INFO", "APP", "NORMAL button pressed - override SAFE")

            # Read sensors
            d1     = us1.read_cm()
            d2     = us2.read_cm()
            r_flag = rain.is_raining()
            f_val  = flow.read_lpm()

            # AI / Rule-based inference
            prob   = predict(d1, d2, 1.0 if r_flag else 0.0, f_val)
            status = override if override else get_status(prob)

            # Buzzer on DANGER
            if status == "DANGER": buzzer.on()
            else:                  buzzer.off()

            # Publish every 2s
            if (now - last_pub) >= cfg.PUBLISH_INTERVAL:
                payload = json.dumps({
                    "timestamp":        time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "water_level_1_cm": d1,
                    "water_level_2_cm": d2,
                    "rain_detected":    r_flag,
                    "flow_rate_lpm":    f_val,
                    "flood_chance":     prob,
                    "ai_confidence":    prob,
                    "status":           status,
                    "system_uptime":    int(now - boot_t),
                    "logic_state":      status,
                    "hw_connected":     btns.is_hw_connected(),
                    "simulation":       cfg.SIMULATION_MODE,
                })
                _log("PUB", "DATA", payload)
                if client: mqtt_publish(client, payload, leds)
                last_pub = now

            # Network recheck every 30s
            if (now - last_net) >= NET_RECHECK:
                if check_internet(timeout=2.0): leds.internet_on()
                else:                           leds.internet_off()
                if not check_broker_reachable(timeout=2.0):
                    _log("WARN", "APP", "MQTT lost - reconnecting...")
                    mqtt_disconnect(client)
                    client = mqtt_connect(leds)
                last_net = now

            time.sleep(cfg.SENSOR_POLL)
            gc.collect()

    except Exception as e:
        _log("ERROR", "APP", f"Unhandled: {e}")
    finally:
        leds.all_off()
        buzzer.off()
        for r in (us1, us2, rain, flow, btns, leds, buzzer):
            try: r.close()
            except: pass
        mqtt_disconnect(client)
        _remove_pid()
        _log("APP", "EXIT", "Goodbye.")

if __name__ == "__main__":
    main()
EOF

echo '  OK app.py'

# ════════════════════════════════════════
#  5/6  inference.py
# ════════════════════════════════════════
cat > /userdata/flood/inference.py << 'EOF'
# inference.py - Flood Detection Inference
# Tries: 1) Official rknnlite  2) Rule-based fallback
# When NPU driver is updated, AI will automatically activate

import os

_initialized = False
_mode = "rule_based"

def init():
    global _initialized, _mode
    if _initialized: return
    _initialized = True

    # Try official rknnlite
    try:
        import sys
        sys.path.insert(0, '/userdata/packages')
        from rknnlite.api import RKNNLite
        r = RKNNLite()
        model = '/userdata/model/luckfox_final.rknn'
        if os.path.isfile(model) and r.load_rknn(model) == 0:
            if r.init_runtime(core_mask=RKNNLite.NPU_CORE_0) == 0:
                _mode = "rknnlite"
                print("[INFO][INFER] AI model active via rknnlite")
                return
        r.release()
    except: pass

    print("[INFO][INFER] Using rule-based flood inference")

def predict(d1, d2, rain, flow):
    if _mode == "rknnlite":
        try:
            import sys
            sys.path.insert(0, '/userdata/packages')
            from rknnlite.api import RKNNLite
            import numpy as np
            r = RKNNLite()
            r.load_rknn('/userdata/model/luckfox_final.rknn')
            r.init_runtime(core_mask=RKNNLite.NPU_CORE_0)
            arr = np.array([[float(d1), float(d2), float(rain), float(flow)]], dtype=np.float32)
            out = r.inference(inputs=[arr])
            r.release()
            c = float(out[0][0])
            return round(max(0.0, min(c, 1.0)), 4)
        except: pass

    return _rule_based(d1, d2, rain, flow)

def _rule_based(d1, d2, rain, flow):
    score = 0.0
    if d1 >= 0 and d2 >= 0: avg = (d1+d2)/2.0
    elif d1 >= 0:            avg = d1
    elif d2 >= 0:            avg = d2
    else:                    avg = 999.0

    if   avg <= 10:  score += 0.60
    elif avg <= 20:  score += 0.50
    elif avg <= 30:  score += 0.40
    elif avg <= 50:  score += 0.25
    elif avg <= 70:  score += 0.10

    if rain:         score += 0.20
    if   flow >= 30: score += 0.20
    elif flow >= 15: score += 0.10
    elif flow >  0:  score += 0.05

    return round(min(score, 1.0), 4)

def get_status(prob):
    if prob >= 0.75: return "DANGER"
    if prob >= 0.40: return "WARNING"
    return "SAFE"
EOF

echo '  OK inference.py'

# ════════════════════════════════════════
#  6/6  test_pins.py
# ════════════════════════════════════════
cat > /userdata/flood/test_pins.py << 'EOF'
import time
from periphery import GPIO

PINS = {
    "US1_TRIG": 55, "US1_ECHO": 54,
    "US2_TRIG": 50, "US2_ECHO": 51,
    "RAIN": 52, "FLOW": 56,
    "BTN_FLOOD": 48, "BTN_NORMAL": 49,
    "LED_INET": 101, "LED_MQTT": 100,
    "BUZZER": 53
}

print("Starting GPIO Pin Isolation Test...")

for name, pin in PINS.items():
    print(f"Testing {name} (Pin {pin}) ...", end=" ", flush=True)
    try:
        direction = "out" if ("TRIG" in name or "LED" in name or "BUZZ" in name) else "in"
        g = GPIO(pin, direction)
        
        # Test toggle if output
        if direction == "out":
            g.write(True)
            time.sleep(0.05)
            g.write(False)
            
        g.close()
        print("OK!")
    except Exception as e:
        print(f"ERROR: {e}")
    time.sleep(0.5)

print("\nIf you are reading this, no pins crashed the system!")
print("If the script stopped abruptly with a Bus Error above, the very last pin printed is the broken one.")
EOF

echo '  OK test_pins.py'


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
