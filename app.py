import gc, sys, os, signal, time, json, random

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
from inference import (predict, get_status, get_confirmed_status,
                       get_candidate_info, get_mode,
                       init as init_inference, cleanup)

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

# ── Simulation ─────────────────────────────────────────────
def run_simulation(flood_scenario, buzzer, leds, client, btns):
    """
    flood_scenario=True  -> BTN_FLOOD -> rising water, danger, recede
    flood_scenario=False -> BTN_NORMAL -> calm safe readings
    Interrupt by pressing the *opposite* button or if hw state triggers.
    """
    label = "FLOOD" if flood_scenario else "NORMAL"
    _log("INFO", "SIM", f"{label} simulation started")
    _log("INFO", "SIM", "Press the opposite button to interrupt simulation")
    buzzer.beep(3 if flood_scenario else 2, on_ms=100, off_ms=80)

    # Enable simulation flag for ButtonReader / hardware sensors
    cfg.SIMULATION_MODE = True
    boot_t = time.monotonic()

    if flood_scenario:
        sequence = []
        for i in range(20): sequence.append((80.0+i*0.5, 85.0+i*0.5, False, 0.5))
        for i in range(40):
            d = max(5.0, 95.0 - i*2.3)
            f = min(45.0, i*1.1)
            r = i > 10
            sequence.append((d, d+2.0, r, f))
        for i in range(20): sequence.append((3.0+i*0.2, 4.0+i*0.2, True, 40.0+i*0.5))
        for i in range(30):
            d = min(80.0, 5.0 + i*2.5)
            f = max(0.0, 45.0 - i*1.5)
            r = i < 15
            sequence.append((d, d+2.0, r, f))
        for i in range(20): sequence.append((80.0+i, 85.0+i, False, 0.5))
    else:
        sequence = []
        for i in range(100):
            d1 = round(60.0 + random.uniform(-10, 10), 1)
            d2 = round(65.0 + random.uniform(-10, 10), 1)
            r  = random.random() < 0.05
            f  = round(random.uniform(0, 3), 1)
            sequence.append((d1, d2, r, f))

    last_confirmed = None

    for step, (d1, d2, r_flag, flow) in enumerate(sequence):
        # Allow interruption using opposite buttons
        if flood_scenario and btns.normal_pressed():
            _log("WARN", "SIM", "Interrupted by NORMAL button - returning to LIVE")
            buzzer.beep(3, on_ms=50, off_ms=50)
            break
        elif not flood_scenario and btns.flood_pressed():
            _log("WARN", "SIM", "Interrupted by FLOOD button - returning to LIVE")
            buzzer.beep(3, on_ms=50, off_ms=50)
            break

        smooth_prob, confirmed, raw_prob, cand_count, needed, changed = predict(d1, d2, 1.0 if r_flag else 0.0, flow)
        candidate, _ = get_candidate_info()

        _log("SIM", "STEP",
             f"[{step+1:3d}/{len(sequence)}] D1={d1:6.1f} D2={d2:6.1f} Rain={'Y' if r_flag else 'N'} Flow={flow:5.1f} "
             f"Raw={raw_prob:.3f} Smooth={smooth_prob:.3f} Cand={candidate}({cand_count}/{needed}) Conf={confirmed}")

        if changed:
            if confirmed == "DANGER":
                _log("WARN", "SIM", "*** DANGER CONFIRMED ***")
                buzzer.danger_pattern()
            elif confirmed == "WARNING":
                buzzer.warning_pattern()
            elif confirmed == "SAFE" and last_confirmed in ("DANGER", "WARNING"):
                buzzer.safe_pattern()
            last_confirmed = confirmed

        if confirmed == "DANGER": buzzer.on()
        else:                     buzzer.off()

        payload = json.dumps({
            "timestamp":        time.strftime("%Y-%m-%dT%H:%M:%S"),
            "water_level_1_cm": round(d1, 2),
            "water_level_2_cm": round(d2, 2),
            "rain_detected":    r_flag,
            "flow_rate_lpm":    round(flow, 2),
            "flood_chance":     smooth_prob,
            "raw_probability":  raw_prob,
            "ai_confidence":    smooth_prob,
            "status":           confirmed,
            "candidate_status": candidate,
            "candidate_count":  cand_count,
            "confirm_needed":   needed,
            "inference_mode":   get_mode(),
            "system_uptime":    int(time.monotonic() - boot_t),
            "logic_state":      confirmed,
            "hw_connected":     btns.is_hw_connected(),
            "simulation":       True,
            "sim_type":         label,
            "sim_step":         step + 1,
            "sim_total":        len(sequence),
        })
        if client: mqtt_publish(client, payload, leds)
        time.sleep(cfg.SIM_STEP_INTERVAL)

    buzzer.off()
    cfg.SIMULATION_MODE = False
    _log("INFO", "SIM", f"{label} simulation ended - back to LIVE")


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
    print(f"| Overall Hardware:  {'PASS' if hw_ok else 'FAIL'}")
    print(f"| Internet:          {net['internet']}")
    print(f"| Broker:            {net['broker_reachable']}")
    print(f"| AI Mode:           {get_mode().upper()}")
    print(f"| Confirmations Req: DANGER={cfg.CONFIRM_DANGER} WARNING={cfg.CONFIRM_WARNING} SAFE={cfg.CONFIRM_SAFE}")
    print(f"| HW Circuit:        {'Connected' if btns.is_hw_connected() else 'Not connected'}")
    print(f"| Simulation:        {'ON' if cfg.SIMULATION_MODE else 'OFF'}")
    print("+=========================================+\n")

    # Startup beep - 2 beeps = ready
    buzzer.beep(2, on_ms=100, off_ms=100)
    _log("INFO", "APP", f"LIVE mode - {get_mode().upper()}")
    _log("INFO", "APP", "Press BTN_FLOOD or BTN_NORMAL to trigger test sequence.")

    boot_t         = time.monotonic()
    last_pub       = 0.0
    last_net       = time.monotonic()
    last_confirmed = None
    NET_RECHECK    = 30.0

    try:
        while running:
            now = time.monotonic()

            # ── Simulation trigger buttons ─────────────────
            if btns.flood_pressed():
                _log("INFO", "APP", "BTN_FLOOD -> starting FLOOD simulation")
                run_simulation(True, buzzer, leds, client, btns)
                _log("INFO", "APP", "Returned to LIVE mode")
                buzzer.beep(2, on_ms=150, off_ms=100)
                continue

            if btns.normal_pressed():
                _log("INFO", "APP", "BTN_NORMAL -> starting NORMAL simulation")
                run_simulation(False, buzzer, leds, client, btns)
                _log("INFO", "APP", "Returned to LIVE mode")
                buzzer.beep(2, on_ms=150, off_ms=100)
                continue

            # Read sensors
            d1     = us1.read_cm()
            d2     = us2.read_cm()
            r_flag = rain.is_raining()
            f_val  = flow.read_lpm()

            # AI / Rule-based inference with mult-reading confirmation
            smooth_prob, confirmed, raw_prob, cand_count, needed, changed = predict(d1, d2, 1.0 if r_flag else 0.0, f_val)
            candidate, _ = get_candidate_info()
            status = confirmed

            # Play buzzer pattern on confirmed state change
            if changed:
                _log("INFO", "APP", f"STATUS CONFIRMED: {last_confirmed} -> {confirmed} (raw={raw_prob:.3f} smooth={smooth_prob:.3f})")
                if confirmed == "DANGER" and cfg.BUZZER_ON_DANGER:
                    buzzer.danger_pattern()
                elif confirmed == "WARNING" and cfg.BUZZER_BEEP_WARNING:
                    buzzer.warning_pattern()
                elif confirmed == "SAFE" and last_confirmed in ("DANGER","WARNING"):
                    buzzer.safe_pattern()
                last_confirmed = confirmed

            # Buzzer continuous on DANGER
            if status == "DANGER" and cfg.BUZZER_ON_DANGER: buzzer.on()
            else: buzzer.off()

            # Publish every 2s
            if (now - last_pub) >= cfg.PUBLISH_INTERVAL:
                payload = json.dumps({
                    "timestamp":        time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "water_level_1_cm": d1,
                    "water_level_2_cm": d2,
                    "rain_detected":    r_flag,
                    "flow_rate_lpm":    f_val,
                    "flood_chance":     smooth_prob,
                    "raw_probability":  raw_prob,
                    "ai_confidence":    smooth_prob,
                    "status":           status,
                    "candidate_status": candidate,
                    "candidate_count":  cand_count,
                    "confirm_needed":   needed,
                    "inference_mode":   get_mode(),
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
        _log("ERROR", "APP", f"Unhandled exception: {e}")
        import traceback
        traceback.print_exc()
    finally:
        leds.all_off()
        buzzer.off()
        cleanup()
        for r in (us1, us2, rain, flow, btns, leds, buzzer):
            try: r.close()
            except: pass
        mqtt_disconnect(client)
        _remove_pid()
        _log("APP", "EXIT", "Goodbye.")

if __name__ == "__main__":
    main()
