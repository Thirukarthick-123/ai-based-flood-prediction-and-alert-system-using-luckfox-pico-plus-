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
