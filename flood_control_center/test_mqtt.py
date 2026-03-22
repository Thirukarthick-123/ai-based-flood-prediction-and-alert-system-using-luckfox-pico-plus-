import paho.mqtt.client as mqtt
import json, time

client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
client.connect("127.0.0.1", 1884)
payload = {
    "timestamp": "2026-03-21T15:48:52",
    "water_level_1_cm": -1.0,
    "water_level_2_cm": 30.0,
    "rain_detected": False,
    "flow_rate_lpm": 12.0,
    "flood_chance": 0.85,
    "status": "DANGER",
    "inference_mode": "ai_npu",
    "system_uptime": 120,
    "logic_state": "DANGER",
    "hw_connected": True,
    "simulation": True
}
time.sleep(1)
client.publish("flood/prediction", json.dumps(payload))
client.disconnect()
print("Sent DANGER payload")
