# inference.py - AI Flood Detection Inference
# Uses NPU zero-copy API via C binary (rknn_infer)
# Falls back to rule-based if NPU unavailable
# Intelligent multi-reading confirmation to avoid false alarms

import os, subprocess, collections, time

_mode      = "rule_based"
_model     = "/userdata/model/luckfox_final.rknn"
_infer_bin = "/userdata/rknn_infer"
_lib_path  = "/oem/usr/lib"

# ── Confirmation settings ──────────────────────────────────
# How many consecutive readings needed to confirm a status change
CONFIRM_DANGER  = 3   # 3 × >= 0.75 = confirmed DANGER
CONFIRM_WARNING = 4   # 4 × >= 0.40 = confirmed WARNING
CONFIRM_SAFE    = 5   # 5 × <  0.40 = confirmed SAFE

# State
_history     = collections.deque(maxlen=10)
_confirmed   = "SAFE"
_candidate   = "SAFE"
_cand_count  = 0
_last_change = 0


def init():
    global _mode
    if os.path.isfile(_infer_bin) and os.path.isfile(_model):
        try:
            r = subprocess.run(
                [_infer_bin, _model, "50.0", "50.0", "0.0", "0.0"],
                env={"LD_LIBRARY_PATH": _lib_path},
                capture_output=True, text=True, timeout=5
            )
            val = float(r.stdout.strip())
            if 0.0 <= val <= 1.0:
                _mode = "ai_npu"
                print(f"[INFO][INFER] AI model active on NPU (test={val:.4f})")
                return
        except Exception as e:
            print(f"[WARN][INFER] NPU test failed: {e}")
    
    # Optional fallback to Python rknnlite if binary isn't present
    try:
        import sys
        sys.path.insert(0, '/userdata/packages')
        from rknnlite.api import RKNNLite
        r = RKNNLite()
        if os.path.isfile(_model) and r.load_rknn(_model) == 0:
            if r.init_runtime(core_mask=RKNNLite.NPU_CORE_0) == 0:
                _mode = "rknnlite"
                print("[INFO][INFER] AI model active via rknnlite (Python)")
                r.release()
                return
        r.release()
    except:
        pass

    print("[INFO][INFER] Using rule-based inference")


def _raw_predict(d1, d2, rain, flow):
    """Single raw prediction from NPU or rule-based"""
    sd1 = d1 if d1 >= 0 else 999.0
    sd2 = d2 if d2 >= 0 else 999.0
    if _mode == "ai_npu":
        try:
            r = subprocess.run(
                [_infer_bin, _model,
                 str(round(sd1, 2)), str(round(sd2, 2)),
                 str(1.0 if rain else 0.0), str(round(flow, 2))],
                env={"LD_LIBRARY_PATH": _lib_path},
                capture_output=True, text=True, timeout=5
            )
            val = float(r.stdout.strip())
            return round(max(0.0, min(1.0, val)), 4)
        except:
            pass
    elif _mode == "rknnlite":
        try:
            import sys
            sys.path.insert(0, '/userdata/packages')
            from rknnlite.api import RKNNLite
            import numpy as np
            r = RKNNLite()
            r.load_rknn(_model)
            r.init_runtime(core_mask=RKNNLite.NPU_CORE_0)
            arr = np.array([[float(sd1), float(sd2), float(1.0 if rain else 0.0), float(flow)]], dtype=np.float32)
            out = r.inference(inputs=[arr])
            r.release()
            c = float(out[0][0])
            return round(max(0.0, min(1.0, c)), 4)
        except:
            pass

    return _rule_based(sd1, sd2, rain, flow)


def predict(d1, d2, rain, flow):
    """
    Returns: (smooth_prob, confirmed_status, raw_prob,
              cand_count, needed, status_changed)
    - smooth_prob: rolling average of last 10 readings
    - confirmed_status: only changes after N consecutive readings
    - raw_prob: single reading from NPU
    - cand_count: how many consecutive readings for current candidate
    - needed: how many needed to confirm
    - status_changed: True if confirmed status just changed
    """
    global _confirmed, _candidate, _cand_count, _last_change

    raw_prob = _raw_predict(d1, d2, rain, flow)
    _history.append(raw_prob)

    # Raw status from this single reading
    if   raw_prob >= 0.75: raw_status = "DANGER"
    elif raw_prob >= 0.40: raw_status = "WARNING"
    else:                  raw_status = "SAFE"

    # Count consecutive readings for candidate
    if raw_status == _candidate:
        _cand_count += 1
    else:
        _candidate  = raw_status
        _cand_count = 1

    # Check if candidate is confirmed
    needed = {
        "DANGER":  CONFIRM_DANGER,
        "WARNING": CONFIRM_WARNING,
        "SAFE":    CONFIRM_SAFE,
    }[_candidate]

    status_changed = False
    if _cand_count >= needed and _candidate != _confirmed:
        _confirmed    = _candidate
        _last_change  = time.time()
        status_changed = True
        print(f"[INFO][INFER] CONFIRMED: {_confirmed} "
              f"(after {_cand_count} readings, prob={raw_prob:.4f})")

    # Smoothed probability = rolling average
    smooth_prob = round(sum(_history) / len(_history), 4) if _history else raw_prob

    return smooth_prob, _confirmed, raw_prob, _cand_count, needed, status_changed


def get_status(prob):
    """Simple threshold-based status (for fallback)"""
    if prob >= 0.75: return "DANGER"
    if prob >= 0.40: return "WARNING"
    return "SAFE"


def get_confirmed_status():
    return _confirmed


def get_candidate_info():
    return _candidate, _cand_count


def get_mode():
    return _mode


def cleanup():
    pass


def _rule_based(d1, d2, rain, flow):
    """Rule-based fallback inference"""
    score = 0.0
    if d1 < 999 and d2 < 999: avg = (d1 + d2) / 2.0
    elif d1 < 999:             avg = d1
    elif d2 < 999:             avg = d2
    else:                      return 0.05  # both sensors offline

    if   avg <= 10:  score += 0.60
    elif avg <= 20:  score += 0.50
    elif avg <= 30:  score += 0.40
    elif avg <= 50:  score += 0.25
    elif avg <= 70:  score += 0.10

    if rain:         score += 0.20
    if   flow >= 30: score += 0.20
    elif flow >= 15: score += 0.10
    elif flow >  0:  score += 0.05

    return round(min(score, 1.0), 4)
