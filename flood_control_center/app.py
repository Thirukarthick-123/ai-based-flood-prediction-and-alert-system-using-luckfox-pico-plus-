"""
AI Flood Prediction System -- Laptop-Side Control Center
========================================================
Flask + Socket.IO + MQTT application that:
  - Subscribes to  luckfox/flood_system  for sensor JSON
  - Logs every reading to  flood_log.csv
  - Pushes data to the web dashboard in real time
  - Broadcasts alerts when flood_chance > 50%
  - Shows real-time flood chance chart
  - Publishes STOP / RESET commands to  pico/control
  - Simple session-based login (admin + users)
"""

import csv
import json
import io
import sys

# Fix Windows console encoding for unicode output
if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
import os
import time
import threading
from collections import deque
from datetime import datetime
from functools import wraps
import requests

# ─── Load Environment Variables ────────────────────────────────────────────────
env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
if os.path.exists(env_path):
    with open(env_path, "r", encoding="utf-8") as _f:
        for _line in _f:
            _line = _line.strip()
            if "=" in _line and not _line.startswith("#"):
                _k, _v = _line.split("=", 1)
                os.environ[_k.strip()] = _v.strip().strip("'\"")

from flask import (
    Flask, render_template, request, jsonify,
    redirect, url_for, session,
)
from flask_socketio import SocketIO
import paho.mqtt.client as mqtt

# Import our custom Python MQTT broker
import mqtt_broker

# ─── Configuration ───────────────────────────────────────────────────────────
BROKER_IP       = "127.0.0.1"          # Laptop / broker address (localhost)
BROKER_PORT     = 1884
TOPIC_SENSOR    = "flood/prediction"
TOPIC_CONTROL   = "pico/control"
CSV_FILE        = os.path.join(os.path.dirname(os.path.abspath(__file__)), "flood_log.csv")
SETTINGS_FILE   = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")
CHART_HISTORY   = 100                  # Keep last N readings for the chart

# ─── User accounts (username → {password, role}) ─────────────────────────────
USERS = {
    "admin":    {"password": "admin123",    "role": "admin"},
    "operator": {"password": "operator123", "role": "user"},
    "viewer":   {"password": "viewer123",   "role": "user"},
}

# ─── Flask + Socket.IO setup ─────────────────────────────────────────────────
app = Flask(__name__)
app.config["SECRET_KEY"] = "flood-ctrl-secret-key-2026"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

# ─── Thread-safe CSV writer ──────────────────────────────────────────────────
csv_lock = threading.Lock()
CSV_HEADERS = ["timestamp", "status", "d1", "d2", "rain", "flow", "flood_chance"]


def _ensure_csv():
    """Create the CSV file with headers if it does not exist."""
    if not os.path.exists(CSV_FILE):
        with open(CSV_FILE, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(CSV_HEADERS)


def log_to_csv(data: dict):
    """Append one sensor reading (with timestamp) to the CSV log."""
    _ensure_csv()
    with csv_lock:
        with open(CSV_FILE, "a", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                data.get("status", ""),
                data.get("d1", ""),
                data.get("d2", ""),
                data.get("rain", ""),
                data.get("flow", ""),
                data.get("flood_chance", ""),
            ])


# ─── Latest reading + chart history (shared state) ───────────────────────────
latest_data = {
    "status": "---",
    "d1": 0.0,
    "d2": 0.0,
    "rain": False,
    "flow": 0,
    "flood_chance": 0,
    "timestamp": "Waiting for data…",
    "simulation": False,
    "inference_mode": "---",
    "system_uptime": 0,
}
data_lock = threading.Lock()

# Ring buffer for chart history: list of {timestamp, flood_chance}
chart_history = deque(maxlen=CHART_HISTORY)
chart_lock = threading.Lock()


def classify_risk(chance: float) -> str:
    """Return SAFE / WARNING / DANGER based on flood_chance percentage."""
    if chance >= 75:
        return "DANGER"
    elif chance >= 40:
        return "WARNING"
    return "SAFE"


# ─── Settings & Alerts ───────────────────────────────────────────────────────
alert_settings = {"enabled": False}
last_status = "SAFE"
last_mqtt_time = 0.0
board_is_online = False

def load_settings():
    global alert_settings
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r") as f:
                alert_settings.update(json.load(f))
        except Exception:
            pass

def save_settings():
    try:
        with open(SETTINGS_FILE, "w") as f:
            json.dump(alert_settings, f)
    except Exception:
        pass

def send_telegram_direct(msg):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if token and chat_id:
        try:
            resp = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", 
                          json={"chat_id": chat_id, "text": msg}, timeout=5)
            if resp.status_code != 200:
                print(f"[TELEGRAM] Error sending direct message: {resp.text}")
        except Exception as e:
            print(f"[TELEGRAM] Direct send failed: {e}")

def send_alert(alert_type, current_data):
    if not alert_settings.get("enabled"):
        return
        
    prob = current_data.get("flood_chance", 0.0) * 100
    level1 = current_data.get("d1", current_data.get("water_level_1_cm", 0.0))
    level2 = current_data.get("d2", current_data.get("water_level_2_cm", 0.0))
    
    if alert_type == "TEST":
        msg = f"🧪 TEST FLOOD ALERT!\nProbability: {prob:.0f}%"
    else:
        msg = f"🚨 FLOOD DANGER!\nProbability: {prob:.0f}%\n" \
              f"Water Level 1: {level1} cm\n" \
              f"Water Level 2: {level2} cm"

    def _post():
        send_telegram_direct(msg)
    threading.Thread(target=_post, daemon=True).start()

def telegram_polling_thread():
    import time
    last_update_id = 0
    while True:
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        
        if not token:
            time.sleep(5)
            continue
            
        try:
            url = f"https://api.telegram.org/bot{token}/getUpdates"
            resp = requests.get(url, params={"offset": int(last_update_id) + 1, "timeout": 10}, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                for res in data.get("result", []):
                    last_update_id = int(res.get("update_id", last_update_id))
                    msg = res.get("message", {})
                    text = msg.get("text", "").lower()
                    sender_chat = str(msg.get("chat", {}).get("id", ""))
                    
                    if text:
                        print(f"[TELEGRAM] Received: {text} from {sender_chat}")

                    if text.startswith(("/status", "/flood", "status")):
                        with data_lock:
                            st = latest_data.get("status", "UNKNOWN")
                            prob = latest_data.get("flood_chance", 0.0) * 100
                            level1 = latest_data.get("d1", 0.0)
                            level2 = latest_data.get("d2", 0.0)
                        
                        reply = f"🌊 Current System Status:\n" \
                                f"Status: {st}\n" \
                                f"Flood Probability: {prob:.1f}%\n" \
                                f"Water Level 1: {level1} cm\n" \
                                f"Water Level 2: {level2} cm"
                                
                        requests.post(f"https://api.telegram.org/bot{token}/sendMessage", 
                                      json={"chat_id": sender_chat, "text": reply}, timeout=5)
            else:
                print(f"[TELEGRAM] Polling Error HTTP {resp.status_code}: {resp.text}")
                time.sleep(5)
        except requests.exceptions.Timeout:
            pass  # Normal for long polling
        except requests.exceptions.RequestException as e:
            print(f"[TELEGRAM] API Network Error: {e}")
            time.sleep(5)
        except Exception as e:
            print(f"[TELEGRAM] Unexpected Polling Error: {e}")
        time.sleep(2)


def watchdog_thread():
    import time
    global board_is_online
    
    # Wait initially so we don't spam triggers immediately on boot
    time.sleep(10)
    
    while True:
        # Check against last_mqtt_time
        time_since_last_msg = time.time() - last_mqtt_time
        
        # If no message for >15 seconds, and we currently think it's online
        if time_since_last_msg > 15.0 and last_mqtt_time > 0 and board_is_online:
            board_is_online = False
            send_telegram_direct("⚠️ ALERT: Board connection lost! System is not receiving incoming MQTT telemetry.")
            
        time.sleep(5)

# ─── MQTT callbacks ──────────────────────────────────────────────────────────

def on_connect(client, userdata, flags, reason_code, properties=None):
    """Called when connected to the broker."""
    if reason_code == 0:
        print(f"[MQTT] Connected to broker at {BROKER_IP}:{BROKER_PORT}")
        client.subscribe(TOPIC_SENSOR)
        print(f"[MQTT] Subscribed to '{TOPIC_SENSOR}'")
        
        # Sync Board Time: Push laptop's local time to the board
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        client.publish(TOPIC_CONTROL, f"SET_TIME:{now_str}", qos=1)
        print(f"[SYNC] Pushed laptop time to board: {now_str}")
    else:
        print(f"[MQTT] Connection failed — reason code {reason_code}")


def on_disconnect(client, userdata, flags, reason_code, properties=None):
    """Called on unexpected disconnect."""
    print(f"[MQTT] Disconnected (rc={reason_code}). Will auto-reconnect…")


def on_message(client, userdata, msg):
    """Called when an MQTT message arrives."""
    global latest_data, last_status, last_mqtt_time, board_is_online
    
    last_mqtt_time = time.time()
    if not board_is_online:
        board_is_online = True
        send_telegram_direct("✅ NOTIFICATION: Board connection restored! Telemetry is active.")

    print(f"[MQTT] Received message on {msg.topic}")
    try:
        payload = msg.payload.decode("utf-8")
        print(f"[MQTT DEBUG] Raw payload: {payload}")
        data = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"[MQTT] Bad payload on '{msg.topic}': {exc}")
        return
    except Exception as exc:
        print(f"[MQTT] Unexpected error in on_message: {exc}")
        return

    # Map new board keys to what the frontend expects
    mapped_data = {
        "status": data.get("status", "SAFE"),
        "d1": data.get("water_level_1_cm", 0.0),
        "d2": data.get("water_level_2_cm", 0.0),
        "rain": data.get("rain_detected", False),
        "flow": data.get("flow_rate_lpm", 0.0),
        "flood_chance": data.get("flood_chance", 0.0),
        "logic_state": data.get("logic_state", "UNKNOWN"),
        "simulation": data.get("simulation", False),
        "inference_mode": data.get("inference_mode", "rule_based"),
        "system_uptime": data.get("system_uptime", 0),
        "candidate_status": data.get("candidate_status", data.get("status", "SAFE")),
        "candidate_count": data.get("candidate_count", 0),
        "confirm_needed": data.get("confirm_needed", 3),
        "raw_probability": data.get("raw_probability", data.get("flood_chance", 0.0)),
    }

    # Time Handling: Show Board Time but track Laptop Time
    laptop_now = datetime.now()
    ts_board = data.get("timestamp", "").replace("T", " ")
    
    # If board time is missing or wildly off, use laptop time
    if not ts_board or len(ts_board) < 10:
        ts_display = laptop_now.strftime("%Y-%m-%d %H:%M:%S")
    else:
         ts_display = ts_board

    mapped_data["timestamp"] = ts_display
    data = mapped_data

    # Ensure flood_chance is present
    flood_chance = float(data.get("flood_chance", 0))
    data["risk_level"] = data["status"]

    # Update shared state
    with data_lock:
        latest_data.clear()
        latest_data.update(data)

    # Append to chart history
    with chart_lock:
        chart_history.append({
            "timestamp": ts_display,
            "flood_chance": flood_chance,
            "risk_level": data["risk_level"],
        })

    # Log to CSV
    try:
        log_to_csv(data)
    except OSError as exc:
        print(f"[CSV] Write error: {exc}")

    # Push sensor update to all dashboard clients
    socketio.emit("sensor_update", data)

    # ── Status Change Handling & Alerts ──
    global last_status
    current_status = data["status"]
    
    if current_status != last_status:
        print(f"[STATUS CHANGE] {last_status} -> {current_status}")
        
        status_change_payload = {
            "type": "status_change",
            "old_status": last_status,
            "new_status": current_status,
            "timestamp": ts_display,
            "flood_chance": flood_chance * 100,
            "risk_level": data["risk_level"]
        }
        socketio.emit("status_change", status_change_payload)
        
        # Trigger Webhook if DANGER
        if current_status in ("DANGER", "EMERGENCY"):
            send_alert("DANGER", data)
            
        last_status = current_status

    # Console output
    status_tag = "!! EMERGENCY" if data["status"] == "EMERGENCY" else "OK"
    print(
        f"[{ts_display}] {status_tag}  |  "
        f"D1={data['d1']}cm  D2={data['d2']}cm  "
        f"Rain={'YES' if data['rain'] else 'NO'}  "
        f"Flow={data['flow']} pulses  "
        f"Flood={flood_chance:.0f}% ({data['risk_level']})"
    )


# ─── MQTT client setup ───────────────────────────────────────────────────────
mqtt_client = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    client_id="flood_control_center",
)
mqtt_client.on_connect    = on_connect
mqtt_client.on_disconnect = on_disconnect
mqtt_client.on_message    = on_message
mqtt_client.reconnect_delay_set(min_delay=1, max_delay=30)


def start_mqtt():
    """Connect to the broker and start the network loop in a daemon thread."""
    try:
        mqtt_client.connect(BROKER_IP, BROKER_PORT, keepalive=60)
        mqtt_client.loop_start()
        print("[MQTT] Background loop started.")
    except ConnectionRefusedError:
        print(
            f"[MQTT] WARNING: Could not reach broker at {BROKER_IP}:{BROKER_PORT}. "
            "Make sure Mosquitto is running. Will keep retrying..."
        )
        mqtt_client.loop_start()
    except OSError as exc:
        print(f"[MQTT] Network error: {exc}. Will keep retrying...")
        mqtt_client.loop_start()


# ─── Auth helpers ─────────────────────────────────────────────────────────────

def login_required(f):
    """Decorator: redirect to /login if not authenticated."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "username" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    """Decorator: require admin role."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "username" not in session:
            return redirect(url_for("login"))
        if session.get("role") != "admin":
            return jsonify({"error": "Admin access required"}), 403
        return f(*args, **kwargs)
    return wrapper


# ─── Flask routes ─────────────────────────────────────────────────────────────

@app.route("/login", methods=["GET", "POST"])
def login():
    """Login page."""
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = USERS.get(username)
        if user and user["password"] == password:
            session["username"] = username
            session["role"] = user["role"]
            return redirect(url_for("dashboard"))
        error = "Invalid username or password"
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    """Clear session and redirect to login."""
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def dashboard():
    """Serve the real-time dashboard."""
    return render_template(
        "dashboard.html",
        username=session.get("username"),
        role=session.get("role"),
    )


@app.route("/api/latest")
@login_required
def api_latest():
    """Return the most recent sensor reading as JSON."""
    with data_lock:
        return jsonify(latest_data)


@app.route("/api/chart-history")
@login_required
def api_chart_history():
    """Return the last N flood_chance readings for the chart."""
    with chart_lock:
        return jsonify(list(chart_history))


@app.route("/api/settings", methods=["GET", "POST"])
@login_required
def api_settings():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        alert_settings["enabled"] = bool(data.get("enabled", False))
        save_settings()
        return jsonify({"ok": True})
    return jsonify(alert_settings)


@app.route("/api/test_alert", methods=["POST"])
@login_required
def api_test_alert():
    send_alert("TEST", {"flood_chance": 0.99})
    return jsonify({"ok": True})


@app.route("/control", methods=["POST"])
@login_required
def control():
    """
    Publish a control command to the Pico.
    Expects JSON: {"command": "STOP"} or {"command": "RESET"}
    """
    body = request.get_json(silent=True)
    if not body or "command" not in body:
        return jsonify({"error": "Missing 'command' field"}), 400

    cmd = body["command"].upper()
    if cmd not in ("STOP", "RESET"):
        return jsonify({"error": "Command must be STOP or RESET"}), 400

    result = mqtt_client.publish(TOPIC_CONTROL, cmd, qos=1)
    if result.rc == mqtt.MQTT_ERR_SUCCESS:
        user = session.get("username", "unknown")
        print(f"[CTRL] {user} sent '{cmd}' → {TOPIC_CONTROL}")
        return jsonify({"ok": True, "command": cmd})
    else:
        print(f"[CTRL] Publish failed (rc={result.rc})")
        return jsonify({"error": "Publish failed", "rc": result.rc}), 502

# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    _ensure_csv()
    load_settings()
    threading.Thread(target=telegram_polling_thread, daemon=True).start()
    threading.Thread(target=watchdog_thread, daemon=True).start()
    
    # Send a startup message immediately on boot
    threading.Thread(target=lambda: send_telegram_direct("🚀 Dashboard System Online: Backend is ready and awaiting board data."), daemon=True).start()
    
    print("=" * 60)
    print("  AI Flood Prediction -- Control Center")
    print(f"  Broker  : {BROKER_IP}:{BROKER_PORT}")
    print(f"  Sensor  : {TOPIC_SENSOR}")
    print(f"  Control : {TOPIC_CONTROL}")
    print(f"  CSV Log : {CSV_FILE}")
    print("  Alert   : > 50% flood chance")
    print("  Users   : admin / operator / viewer")
    print("=" * 60)

    # Start the custom MQTT + WebSocket broker in a background thread
    broker_thread = threading.Thread(target=mqtt_broker.main, daemon=True)
    broker_thread.start()
    
    # Wait a moment for broker to start listening before Flask connects
    import time
    time.sleep(1)

    start_mqtt()
    socketio.run(app, host="0.0.0.0", port=5000, debug=False, allow_unsafe_werkzeug=True)
