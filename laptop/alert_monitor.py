"""
alert_monitor.py - Flood Alert Monitor (runs on laptop/PC)
Connects to MQTT broker and sends SMS + Gmail alerts on DANGER/WARNING.

Requirements:
  pip install paho-mqtt requests

SMS via Fast2SMS (India): https://www.fast2sms.com
Gmail via SMTP App Password: https://myaccount.google.com/apppasswords
"""

import paho.mqtt.client as mqtt
import requests, json, smtplib, time
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# ── CONFIG ─────────────────────────────────────────────────
BROKER = "192.168.100.1"
PORT   = 1884
TOPIC  = "flood/prediction"

# Gmail (create App Password at myaccount.google.com/apppasswords)
GMAIL_USER     = "your_email@gmail.com"
GMAIL_PASSWORD = "xxxx xxxx xxxx xxxx"   # 16-char App Password
ALERT_TO_EMAIL = "your_email@gmail.com"

# Fast2SMS API (sign up at fast2sms.com, free credits on signup)
FAST2SMS_API   = "YOUR_FAST2SMS_API_KEY"
ALERT_TO_PHONE = "9XXXXXXXXX"            # 10-digit Indian mobile

# Alert cooldown (avoid spam)
ALERT_COOLDOWN = 300   # 5 minutes between alerts

# ── STATE ──────────────────────────────────────────────────
last_status     = None
last_alert_time = 0


# ── EMAIL ──────────────────────────────────────────────────
def send_gmail(subject, body_html):
    try:
        msg = MIMEMultipart()
        msg["From"]    = GMAIL_USER
        msg["To"]      = ALERT_TO_EMAIL
        msg["Subject"] = subject
        msg.attach(MIMEText(body_html, "html"))
        server = smtplib.SMTP("smtp.gmail.com", 587)
        server.starttls()
        server.login(GMAIL_USER, GMAIL_PASSWORD)
        server.send_message(msg)
        server.quit()
        print(f"[ALERT] Gmail sent to {ALERT_TO_EMAIL}")
        return True
    except Exception as e:
        print(f"[ERROR] Gmail failed: {e}")
        return False


# ── SMS ────────────────────────────────────────────────────
def send_sms(message):
    try:
        url     = "https://www.fast2sms.com/dev/bulkV2"
        headers = {"authorization": FAST2SMS_API, "Content-Type": "application/json"}
        payload = {"route": "q", "message": message, "numbers": ALERT_TO_PHONE}
        r = requests.post(url, json=payload, headers=headers, timeout=10)
        result = r.json()
        if result.get("return"):
            print(f"[ALERT] SMS sent to +91{ALERT_TO_PHONE}")
            return True
        else:
            print(f"[ERROR] SMS failed: {result}")
            return False
    except Exception as e:
        print(f"[ERROR] SMS failed: {e}")
        return False


# ── ALERT BODY ─────────────────────────────────────────────
def build_email_body(data, status):
    prob  = data.get("flood_chance", 0) * 100
    d1    = data.get("water_level_1_cm", -1)
    d2    = data.get("water_level_2_cm", -1)
    rain  = data.get("rain_detected", False)
    flow  = data.get("flow_rate_lpm", 0)
    ts    = data.get("timestamp", "")
    mode  = data.get("inference_mode", "rule_based")
    sim   = data.get("simulation", False)

    color = "#ff4444" if status == "DANGER" else "#ff8800"
    icon  = "⚠️" if status == "DANGER" else "⚡"
    sim_note = "<p style='color:#ffaa00'>⚠️ This is a SIMULATION reading</p>" if sim else ""

    return f"""
    <html><body style="font-family:Arial;background:#1a1a2e;color:#fff;padding:20px;">
    {sim_note}
    <h2 style="color:{color};">{icon} FLOOD {status} ALERT</h2>
    <table style="border-collapse:collapse;width:100%;max-width:500px;">
    <tr><td style="padding:8px;color:#aaa;">Time:</td>
        <td style="padding:8px;">{ts}</td></tr>
    <tr><td style="padding:8px;color:#aaa;">Status:</td>
        <td style="padding:8px;color:{color};font-weight:bold;">{status}</td></tr>
    <tr><td style="padding:8px;color:#aaa;">Flood Probability:</td>
        <td style="padding:8px;color:{color};font-weight:bold;">{prob:.1f}%</td></tr>
    <tr><td style="padding:8px;color:#aaa;">Water Level 1:</td>
        <td style="padding:8px;">{"OFFLINE" if d1 < 0 else f"{d1} cm"}</td></tr>
    <tr><td style="padding:8px;color:#aaa;">Water Level 2:</td>
        <td style="padding:8px;">{"OFFLINE" if d2 < 0 else f"{d2} cm"}</td></tr>
    <tr><td style="padding:8px;color:#aaa;">Rain:</td>
        <td style="padding:8px;">{"YES" if rain else "NO"}</td></tr>
    <tr><td style="padding:8px;color:#aaa;">Flow Rate:</td>
        <td style="padding:8px;">{flow} LPM</td></tr>
    <tr><td style="padding:8px;color:#aaa;">AI Mode:</td>
        <td style="padding:8px;">{mode.upper()}</td></tr>
    </table>
    <p style="color:{color};font-size:16px;margin-top:20px;">
    {'⚠️ Immediate action required!' if status == 'DANGER' else 'Monitor the situation closely.'}</p>
    <p style="color:#555;font-size:11px;">Sent by Luckfox Pico Plus Flood Detection System</p>
    </body></html>
    """


# ── MQTT ───────────────────────────────────────────────────
def on_connect(client, userdata, flags, rc):
    print(f"[MQTT] Connected rc={rc}")
    client.subscribe(TOPIC)
    print(f"[MQTT] Subscribed to {TOPIC}")


def on_message(client, userdata, msg):
    global last_status, last_alert_time

    try:
        data   = json.loads(msg.payload)
        status = data.get("status", "SAFE")
        prob   = data.get("flood_chance", 0.0)
        ts     = data.get("timestamp", "")
        sim    = data.get("simulation", False)

        print(f"[{ts}] {status:7s} | prob={prob:.4f} "
              f"| D1={data.get('water_level_1_cm')} "
              f"| D2={data.get('water_level_2_cm')} "
              f"| Rain={data.get('rain_detected')} "
              f"| Flow={data.get('flow_rate_lpm')} "
              f"{'[SIM]' if sim else ''}")

        now = time.time()

        if status != last_status:
            print(f"[STATUS CHANGE] {last_status} -> {status}")

            if status == "DANGER" and (now - last_alert_time) > ALERT_COOLDOWN:
                last_alert_time = now
                sms = (f"FLOOD DANGER! {prob*100:.0f}% "
                       f"W1={data.get('water_level_1_cm')}cm "
                       f"W2={data.get('water_level_2_cm')}cm "
                       f"Rain={'Y' if data.get('rain_detected') else 'N'} "
                       f"Flow={data.get('flow_rate_lpm')}LPM "
                       f"Time:{ts}")
                send_gmail(f"⚠️ FLOOD DANGER ALERT - {prob*100:.0f}%",
                           build_email_body(data, status))
                send_sms(sms)

            elif status == "WARNING" and last_status == "SAFE":
                send_gmail(f"⚡ Flood WARNING - {prob*100:.0f}%",
                           build_email_body(data, status))

            elif status == "SAFE" and last_status in ("DANGER", "WARNING"):
                send_gmail("✅ Flood Alert Cleared",
                           f"<h3 style='color:green;'>All clear at {ts}. "
                           f"Status back to SAFE.</h3>")

            last_status = status

    except Exception as e:
        print(f"[ERROR] Message processing: {e}")


# ── MAIN ───────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 55)
    print("  FLOOD ALERT MONITOR")
    print(f"  MQTT:  {BROKER}:{PORT}")
    print(f"  Topic: {TOPIC}")
    print(f"  SMS:   +91{ALERT_TO_PHONE}")
    print(f"  Email: {ALERT_TO_EMAIL}")
    print(f"  Cooldown: {ALERT_COOLDOWN}s between alerts")
    print("=" * 55)

    client = mqtt.Client()
    client.on_connect = on_connect
    client.on_message = on_message

    while True:
        try:
            client.connect(BROKER, PORT, 60)
            client.loop_forever()
        except Exception as e:
            print(f"[ERROR] MQTT connection failed: {e} - retrying in 5s...")
            time.sleep(5)
