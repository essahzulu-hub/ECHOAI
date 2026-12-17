#!/usr/bin/env python3
"""
SEISMIC ENGINE — Real Hardware Only
No simulation. No math.sin. Null when sensor unavailable.

Real sensors used:
  accelerometer → termux-sensor accelerometer  (m/s², real motion)
  gyroscope     → termux-sensor gyroscope      (rad/s, real rotation)
  step_counter  → termux-sensor step_counter   (hardware pedometer chip)
  heart_rate    → termux-sensor heart_rate     (optical HR, finger on sensor)
"""

import json, logging, math, subprocess, threading, time
from collections import deque

log = logging.getLogger("Seismic")

POLL_HZ   = 10       # polls/sec — reliable on all Termux versions
WINDOW_N  = 40       # 4 seconds at 10Hz


def _run(cmd, timeout=5):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except FileNotFoundError: return -2, ""
    except subprocess.TimeoutExpired: return -3, ""
    except Exception: return -1, ""


def _parse(raw, name):
    """Extract values list from any termux-sensor output format."""
    if not raw: return None
    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith("{"): continue
        try:
            d = json.loads(line)
            if name in d:
                v = d[name].get("values")
                if v: return v
            if "values" in d: return d["values"]
        except Exception: continue
    try:
        d = json.loads(raw)
        if name in d:
            v = d[name].get("values")
            if v: return v
        if "values" in d: return d["values"]
    except Exception: pass
    return None


class SeismicEngine:

    def __init__(self, cfg):
        self.cfg = cfg
        self._running   = False
        self._callbacks = []
        self._lock      = threading.RLock()
        self._latest    = {}
        self._history   = deque(maxlen=200)

        # Accelerometer ring buffers (raw m/s²)
        self._bx = deque(maxlen=WINDOW_N * 2)
        self._by = deque(maxlen=WINDOW_N * 2)
        self._bz = deque(maxlen=WINDOW_N * 2)

        # Gyroscope ring buffers (raw rad/s)
        self._bgx = deque(maxlen=WINDOW_N * 2)
        self._bgy = deque(maxlen=WINDOW_N * 2)
        self._bgz = deque(maxlen=WINDOW_N * 2)

        # Hardware sensor states
        self._accel_ok = None   # None=untested, True=ok, False=unavailable
        self._gyro_ok  = None
        self._hr_ok    = None
        self._step_ok  = None

        # Latest hardware readings
        self._hr_bpm     = 0.0
        self._hr_ts      = 0.0
        self._step_total = None
        self._step_ts    = 0.0
        self._step_rate  = 0.0   # steps/sec from hardware counter delta

        log.info("Seismic engine ready (hardware only — no simulation)")

    def subscribe(self, fn):
        self._callbacks.append(fn)
        return lambda: self._callbacks.remove(fn)

    def start(self):
        self._running = True
        threading.Thread(target=self._poll_accel,  daemon=True).start()
        threading.Thread(target=self._poll_gyro,   daemon=True).start()
        threading.Thread(target=self._poll_hr,     daemon=True).start()
        threading.Thread(target=self._poll_steps,  daemon=True).start()
        threading.Thread(target=self._analysis_loop, daemon=True).start()
        log.info("Seismic running")

    def stop(self): self._running = False

    def get_latest(self):
        with self._lock: return dict(self._latest)

    def get_history(self):
        with self._lock: return list(self._history)

    # ── polling threads ───────────────────────────────────────────────────────

    def _poll_accel(self):
        fails = 0
        while self._running:
            rc, raw = _run(["termux-sensor", "-s", "accelerometer", "-n", "1"], 4)
            vals = _parse(raw, "accelerometer") if rc == 0 else None
            if vals and len(vals) >= 3:
                self._accel_ok = True
                fails = 0
                with self._lock:
                    self._bx.append(float(vals[0]))
                    self._by.append(float(vals[1]))
                    self._bz.append(float(vals[2]))
            else:
                fails += 1
                if fails >= 3 and self._accel_ok is None:
                    self._accel_ok = False
                    log.warning(f"Accelerometer unavailable (rc={rc})")
            time.sleep(1.0 / POLL_HZ)

    def _poll_gyro(self):
        fails = 0
        while self._running:
            rc, raw = _run(["termux-sensor", "-s", "gyroscope", "-n", "1"], 4)
            vals = _parse(raw, "gyroscope") if rc == 0 else None
            if vals and len(vals) >= 3:
                self._gyro_ok = True
                fails = 0
                with self._lock:
                    self._bgx.append(float(vals[0]))
                    self._bgy.append(float(vals[1]))
                    self._bgz.append(float(vals[2]))
            else:
                fails += 1
                if fails >= 3 and self._gyro_ok is None:
                    self._gyro_ok = False
                    log.info("Gyroscope unavailable")
            time.sleep(0.2)

    def _poll_hr(self):
        """Optical heart rate sensor — only updates when finger is on it."""
        time.sleep(5)
        while self._running:
            rc, raw = _run(["termux-sensor", "-s", "heart_rate", "-n", "1"], 8)
            vals = _parse(raw, "heart_rate") if rc == 0 else None
            if vals:
                bpm = float(vals[0])
                if 30 < bpm < 220:
                    with self._lock:
                        self._hr_bpm = bpm
                        self._hr_ts  = time.time()
                    self._hr_ok = True
                    log.debug(f"HR: {bpm} BPM")
                else:
                    if self._hr_ok is None: self._hr_ok = False
            else:
                if self._hr_ok is None and rc == 0:
                    self._hr_ok = False
                    log.info("Heart rate sensor unavailable")
            time.sleep(30)

    def _poll_steps(self):
        """Hardware step counter — cumulative count from pedometer chip."""
        time.sleep(2)
        while self._running:
            rc, raw = _run(["termux-sensor", "-s", "step_counter", "-n", "1"], 4)
            vals = _parse(raw, "step_counter") if rc == 0 else None
            if vals:
                count = float(vals[0])
                now   = time.time()
                with self._lock:
                    if self._step_total is not None and self._step_ts > 0:
                        dt = now - self._step_ts
                        if dt > 0:
                            self._step_rate = max(0, count - self._step_total) / dt
                    self._step_total = count
                    self._step_ts    = now
                self._step_ok = True
            else:
                if self._step_ok is None and rc == 0:
                    self._step_ok = False
                    log.info("Step counter unavailable")
            time.sleep(5)

    # ── analysis ─────────────────────────────────────────────────────────────

    def _analysis_loop(self):
        while self._running:
            time.sleep(1.0)
            with self._lock:
                n = len(self._bz)
            if n < 4: continue
            try:
                self._analyze()
            except Exception as e:
                log.debug(f"Analysis: {e}")

    def _analyze(self):
        with self._lock:
            count = min(WINDOW_N, len(self._bz))
            z  = list(self._bz)[-count:]
            x  = list(self._bx)[-count:]
            y  = list(self._by)[-count:]
            gx = list(self._bgx)[-count:] if self._bgx else []
            gy = list(self._bgy)[-count:] if self._bgy else []
            gz = list(self._bgz)[-count:] if self._bgz else []
            hr_bpm    = self._hr_bpm
            hr_ts     = self._hr_ts
            step_rate = self._step_rate
            step_total= self._step_total

        # Remove gravity (rolling mean estimate)
        g_est = sum(z) / len(z)
        z_dg  = [v - g_est for v in z]

        rms_mg  = math.sqrt(sum(v**2 for v in z_dg) / len(z_dg)) * 1000
        peak_mg = max(abs(v) for v in z_dg) * 1000

        result = {
            "ts":         time.time(),
            "rms_mg":     round(rms_mg, 3),
            "peak_mg":    round(peak_mg, 3),
            "activity":   self._classify_activity(rms_mg, step_rate),
            "heartbeat":  self._compute_heartbeat(z_dg, hr_bpm, hr_ts),
            "footstep":   self._compute_footsteps(step_rate, step_total),
            "structural": self._compute_structural(z_dg, peak_mg),
            "machine":    self._compute_machine(z_dg),
            "rotation_rate": self._compute_rotation(gx, gy, gz),
            "sensor_status": {
                "accelerometer": "ok" if self._accel_ok else "unavailable",
                "gyroscope":     "ok" if self._gyro_ok  else "unavailable",
                "heart_rate":    "ok" if self._hr_ok    else "unavailable",
                "step_counter":  "ok" if self._step_ok  else "unavailable",
            },
        }

        with self._lock:
            self._latest = result
            self._history.append(result)

        for cb in list(self._callbacks):
            try: cb(result)
            except Exception: pass

    # ── detectors ────────────────────────────────────────────────────────────

    def _classify_activity(self, rms_mg, step_rate):
        if self._step_ok:
            if step_rate > 1.5:  return "running"
            if step_rate > 0.3:  return "walking"
        if rms_mg < 2.0:   return "completely_still"
        if rms_mg < 8.0:   return "still"
        if rms_mg > 15.0 and (not self._step_ok or step_rate < 0.1):
            return "in_vehicle"
        return "ambient_motion"

    def _compute_heartbeat(self, z_dg, hw_bpm, hw_ts):
        # Prefer hardware HR sensor (most accurate)
        if hw_bpm > 0 and (time.time() - hw_ts) < 35:
            return {
                "detected":   True,
                "bpm":        round(hw_bpm, 1),
                "confidence": 0.95,
                "source":     "heart_rate_sensor",
                "rms_mg":     round(math.sqrt(sum(v**2 for v in z_dg)/len(z_dg))*1000, 4),
            }

        # Accelerometer autocorrelation — only when phone is very still
        n   = len(z_dg)
        rms = math.sqrt(sum(v**2 for v in z_dg) / n) * 1000
        if n < 16 or rms > 50 or rms < 0.5:
            return {"detected": False, "bpm": 0, "confidence": 0.0, "source": "accel"}

        mean  = sum(z_dg) / n
        dm    = [v - mean for v in z_dg]
        var   = sum(v**2 for v in dm) / n + 1e-12

        min_lag = max(1, int(POLL_HZ / 3.0))
        max_lag = min(n - 1, int(POLL_HZ / 0.8))
        best_lag, best_r = min_lag, 0.0
        for lag in range(min_lag, max_lag + 1):
            r = sum(dm[j] * dm[j+lag] for j in range(n - lag)) / ((n - lag) * var)
            if r > best_r: best_r, best_lag = r, lag

        if best_r < 0.3:
            return {"detected": False, "bpm": 0, "confidence": 0.0, "source": "accel"}

        bpm = round(60.0 * POLL_HZ / best_lag, 1)
        if not (40 < bpm < 200):
            return {"detected": False, "bpm": 0, "confidence": 0.0, "source": "accel"}

        return {
            "detected":   True, "bpm": bpm,
            "confidence": round(float(best_r), 3),
            "source":     "accel_autocorr",
            "rms_mg":     round(rms, 4),
        }

    def _compute_footsteps(self, step_rate, step_total):
        if not self._step_ok:
            return {
                "detected": False, "count": 0,
                "cadence_hz": 0, "cadence_bpm": 0,
                "approaching": False, "source": "hardware_pedometer",
                "status": "unavailable",
            }
        detected = step_rate > 0.1
        return {
            "detected":    detected,
            "count":       int(step_total or 0),
            "cadence_hz":  round(step_rate, 3),
            "cadence_bpm": round(step_rate * 60, 1),
            "approaching": False,
            "source":      "hardware_pedometer",
            "status":      "ok",
        }

    def _compute_structural(self, z_dg, peak_mg):
        n    = len(z_dg)
        mean = sum(z_dg) / n
        var  = sum((v - mean)**2 for v in z_dg) / n
        std  = math.sqrt(var)
        kurt = (sum((v - mean)**4 for v in z_dg) / (n * std**4)
                if std > 1e-9 else 3.0)

        event = ("impact"     if kurt > 10 and peak_mg > 100 else
                 "vibration"  if kurt > 5  and peak_mg > 30  else
                 "continuous" if peak_mg > 5                  else "quiet")
        dom = self._dominant_freq(z_dg)
        return {
            "event_type":  event,
            "kurtosis":    round(kurt, 2),
            "dominant_hz": round(dom, 1),
            "rms_mg":      round(math.sqrt(var) * 1000, 3),
            "peak_mg":     round(peak_mg, 3),
        }

    def _compute_machine(self, z_dg):
        rms = math.sqrt(sum(v**2 for v in z_dg) / len(z_dg)) * 1000
        if rms < 3:
            return {"detected": False, "machine_type": "none", "vibration_rms": round(rms, 2)}
        dom = self._dominant_freq(z_dg)
        mtype = ("ac_motor_50hz"    if 48 <= dom <= 52  else
                 "compressor_60hz"  if 58 <= dom <= 62  else
                 "washing_machine"  if 25 <= dom <= 35  else
                 "hvac_fan"         if 10 <= dom <= 20  else
                 "high_speed_motor" if dom > 80         else "unknown")
        return {
            "detected":      rms > 5 and dom > 3,
            "dominant_hz":   [round(dom, 1)],
            "machine_type":  mtype,
            "vibration_rms": round(rms, 3),
        }

    def _compute_rotation(self, gx, gy, gz):
        if not gx or not gy or not gz: return 0.0
        n = min(len(gx), len(gy), len(gz))
        mags = [math.sqrt(gx[i]**2 + gy[i]**2 + gz[i]**2) for i in range(n)]
        return round(sum(mags) / len(mags), 4)

    def _dominant_freq(self, sig):
        n = len(sig)
        if n < 4: return 0.0
        best_k, best_e = 1, 0.0
        for k in range(1, n // 2 + 1):
            re = sum(sig[j] * math.cos(2*math.pi*k*j/n) for j in range(n)) / n
            im = sum(sig[j] * math.sin(2*math.pi*k*j/n) for j in range(n)) / n
            e  = re**2 + im**2
            if e > best_e: best_e, best_k = e, k
        return best_k * POLL_HZ / n
