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

# -- Status Thresholds --------------------------
DANGER_THRESHOLD  = 0.75
WARNING_THRESHOLD = 0.40

# -- Confirmation (readings needed to confirm status) --
CONFIRM_DANGER  = 3
CONFIRM_WARNING = 4
CONFIRM_SAFE    = 5

# -- Buzzer -------------------------------------
BUZZER_ON_DANGER    = True
BUZZER_BEEP_WARNING = True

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
SIM_STEP_INTERVAL = 2.0
