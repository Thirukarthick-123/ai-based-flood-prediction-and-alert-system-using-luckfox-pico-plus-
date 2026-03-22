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
