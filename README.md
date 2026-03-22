# Flood Detection System — Luckfox Pico Plus

Real-time AI-powered flood detection using edge NPU inference on Luckfox Pico Plus (RV1103).

## Hardware
- **Board:** Luckfox Pico Plus (RV1103, armv7l, 64MB RAM, Buildroot)
- **NPU:** RV1103 built-in NPU (RKNN runtime 1.6.0)
- **Sensors:** 2× HC-SR04 ultrasonic, rain sensor, flow meter
- **Actuators:** Buzzer, 2× LEDs, 3× buttons

## Pin Map
| Signal | GPIO | Board Pin | Notes |
|--------|------|-----------|-------|
| US1_TRIG | 55 | 4 | Direct 3.3V |
| US1_ECHO | 54 | 5 | LLC 5V→3.3V |
| US2_TRIG | 50 | 15 | Direct 3.3V |
| US2_ECHO | 51 | 16 | LLC 5V→3.3V |
| RAIN_PIN | 52 | 7 | Direct |
| FLOW_PIN | 56 | 19 | LLC 5V→3.3V |
| BTN_FLOOD | 48 | 12 | pull_down, active HIGH → Start flood sim |
| BTN_NORMAL | 49 | 14 | pull_down, active HIGH → Start normal sim |
| BTN_STOP | 97 | 29 | active HIGH (3.3V) → Stop simulation |
| LED_INTERNET | 101 | 24 | 330Ω |
| LED_MQTT | 100 | 25 | 330Ω |
| BUZZER | 53 | 6 | Active buzzer |

## AI Model
- **Architecture:** MLP (4→128→256→128→64→32→1)
- **Parameters:** ~100K
- **Input:** [dist1_cm, dist2_cm, rain_0or1, flow_lpm]
- **Output:** flood probability 0.0–1.0
- **Training:** 262,800 synthetic samples (1 year)
- **Format:** RKNN (toolkit 1.6.0, rv1103 target, INT8 quantized)
- **Inference:** Zero-copy API via C binary on NPU

## Status Thresholds
| Status | Probability |
|--------|-------------|
| SAFE | < 0.40 |
| WARNING | 0.40 – 0.75 |
| DANGER | ≥ 0.75 |

## Confirmation Logic
| Status | Readings Required |
|--------|------------------|
| DANGER | 3 consecutive |
| WARNING | 4 consecutive |
| SAFE | 5 consecutive |

## MQTT Payload
```json
{
  "timestamp": "2026-03-22T10:00:00",
  "water_level_1_cm": 25.4,
  "water_level_2_cm": 28.1,
  "rain_detected": true,
  "flow_rate_lpm": 12.5,
  "flood_chance": 0.6511,
  "raw_probability": 0.6800,
  "ai_confidence": 0.6511,
  "status": "WARNING",
  "candidate_status": "WARNING",
  "candidate_count": 4,
  "confirm_needed": 4,
  "inference_mode": "ai_npu",
  "system_uptime": 3600,
  "logic_state": "WARNING",
  "hw_connected": true,
  "simulation": false
}
```

## Quick Start
```sh
# Deploy on board
sh /userdata/deploy_final.sh

# Run live
PYTHONPATH=/userdata/flood:/userdata:/userdata/packages python3 /userdata/flood/app.py

# Run simulation (press BTN_FLOOD or BTN_NORMAL after starting)
python3 /userdata/flood/app.py
```

## Project Structure
```
board/
  config.py        - All pin and system configuration
  hardware.py      - Sensor and GPIO drivers
  inference.py     - AI NPU inference + rule-based fallback
  app.py           - Main application loop
  network.py       - MQTT and network utilities
  deploy_final.sh  - One-shot deploy script

model/
  convert_rknn.py  - ONNX → RKNN conversion script
  train_model.py   - Colab training script
  calib_data.py    - Calibration dataset generator
  rknn_infer.c     - C binary for zero-copy NPU inference

laptop/
  alert_monitor.py - SMS + Gmail alert monitor

docs/
  pinout.md        - Full pin reference
  npu_notes.md     - NPU driver investigation notes
```

---

## 🚀 Recent Updates (Workspace Integration)

This project has been newly structured and cleaned up to provide a unified workflow:
1. **Control Center Integration**: The full `flood_control_center` web dashboard directory has been merged directly into this project root. Both edge prediction scripts and the web interface can now be managed from the same workspace.
2. **Project Cleanup**: Over 30 temporary diagnostic, download, and obsolete wheel files have been permanently cleared from the root directory to maintain a pristine environment. 
3. **Tools Archive**: Essential deployment utilities (such as `sync_deploy.py` and `test_pins.py`) have been neatly organized into a dedicated `tools/` folder.
4. **Enhanced Intelligence & Fail-safes**: 
   - `hardware.py` continues to utilize robust flow sensor "stuck value" watchdogs and physical circuit connectivity verifiers.
   - `inference.py` now features a 10-reading rolling average logic that validates DANGER/WARNING states before triggering the buzzer or alerts, drastically reducing false alarms.
