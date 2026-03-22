# Hardware Connection Guide: AI Flood Prediction System

This document explains how to connect all sensors, buttons, and LEDs to your **Luckfox Pico Plus**. 

> [!IMPORTANT]
> All GPIO numbers listed below are **Rockchip Sysfs GPIO numbers** as defined in `config.py`. The **Header Pin** refers to the physical position on the 40-pin header.

---

## 📌 Master Pinout Table

| Component | Signal | Header Pin | Rockchip GPIO # | Label on Image | Safety Requirement |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Power (5V)** | VCC | 40 | N/A | VBUS | Main Power for Sensors |
| **Power (3.3V)** | VCC | 36 | N/A | 3V3_OUT | Power for Rain Sensor / LLC |
| **Ground** | GND | 38 | N/A | GND | Connect to Breadboard (-) Rail |
| **Rain Sensor** | Digital | 7 | 52 | GPIO1_C4_d | Moved from Pin 18 to avoid GND |
| **Flow Meter** | Pulse | 19 | 56 | GPIO1_D0_d | **MUST use LLC (5V → 3.3V)** |
| **Ultrasonic 1** | Trig | 4 | 55 | GPIO1_C7_d | Direct connection |
| **Ultrasonic 1** | Echo | 5 | 54 | GPIO1_C6_d | **MUST use LLC (5V → 3.3V)** |
| **Ultrasonic 2** | Trig | 20 | 50 | GPIO1_C2_d | Direct connection |
| **Ultrasonic 2** | Echo | 21 | 51 | GPIO1_C3_d | **MUST use LLC (5V → 3.3V)** |
| **Button: FLOOD** | Switch | 31 | 48 | GPIO1_C0_d | Connect other side to GND |
| **Button: NORMAL**| Switch | 32 | 49 | GPIO1_C1_d | Connect other side to GND |
| **Button: STOP**  | Switch | 27 | 117 | GPIO3_C5_u | Connect other side to GND |
| **Buzzer** | Signal | 6 | 53 | GPIO1_C5_d | Connect other side to GND |
| **LED: Internet** | Anode | 24 | 101 | GPIO3_A5_u | Use 330Ω Resistor |
| **LED: MQTT** | Anode | 25 | 100 | GPIO3_A4_d | Use 330Ω Resistor |

---

## 🔌 Connection Details

### 1. Logic Level Converter (LLC) - CRITICAL
The Luckfox Pico Plus GPIOs are **strictly 3.3V**. The Flow Meter and Ultrasonic Echo pins output **5V signal pulses**. You **MUST** route these through a Logic Level Converter (LLC) before connecting them to the Luckfox.
- **HV (High Voltage)**: Connect to **5V (Pin 40)**
- **LV (Low Voltage)**: Connect to **3.3V (Pin 36)**
- **GNDs**: Connect directly to your breadboard ground rail.

### 2. Ultrasonic Sensors (US1 & US2)
- **VCC**: Connect to **5V (Pin 40)**.
- **GND**: Connect to the common ground rail.
- **Trig**: Connect directly to **Pin 4** (US1) and **Pin 20** (US2).
- **Echo**: Route the 5V signals from the sensors into the HV side of your LLC. Connect the corresponding LV side outputs to **Pin 5** (US1) and **Pin 21** (US2).

### 3. Flow Meter
- **VCC**: Connect to **5V (Pin 40)** (Red wire).
- **GND**: Connect to the common ground rail (Black wire).
- **Signal**: The Yellow wire outputs 5V. Route it into the HV side of your LLC. Connect the corresponding LV side output to **Pin 19**.

### 4. Rain Sensor
- **VCC**: Connect to **3.3V (Pin 36)**.
- **GND**: Connect to the common ground rail.
- **DO (Digital Out)**: Connect directly to **Pin 7**. *(Active High logic is handled in `config.py`)*

### 5. Control Buttons (FLOOD, NORMAL, STOP)
- Connect one leg of each button to its respective Header Pin (**31**, **32**, or **27**).
- Connect the opposite leg of all buttons directly to the common ground rail. *(Internal pull-ups are enabled in software).*

### 6. Status LEDs
- Connect the **Long Leg (Anode +)** of the LEDs to a 330Ω current-limiting resistor, then to Header Pins **24** and **25**.
- Connect the **Short Leg (Cathode -)** to the common ground rail.

### 7. Active Buzzer
- Connect the **Positive (+)** pin of the active buzzer directly to Header **Pin 6**.
- Connect the **Negative (-)** pin directly to the common ground rail.
- *(Note: Active buzzers beep simply by applying a high digital signal, which fits the 3.3V logic level).*

---

## ⚠️ Safety Precautions
1. **Common Ground**: Ensure all sensors, the LLC, and the Luckfox board share a single, unbroken Ground (GND) rail.
2. **Voltage Levels**: Luckfox Pico Plus GPIOs are **NOT 5V tolerant**. Ignoring the LLC instructions above will permanently damage the GPIO pins or the CPU itself.
3. **Power Load**: The 5V pin (VBUS) draws power directly from the USB. Ensure your power supply provides exactly 5V and can handle the combined current draw of all components.
