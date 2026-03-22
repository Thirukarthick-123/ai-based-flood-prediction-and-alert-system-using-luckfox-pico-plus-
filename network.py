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
