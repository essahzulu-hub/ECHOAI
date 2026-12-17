#!/usr/bin/env python3
"""
KINESTHETIC MEMORY ENGINE — Real Hardware Only
No simulation. No math.sin. No fake motion contexts.

Real sensors:
  accelerometer → termux-sensor accelerometer (real x,y,z m/s²)
  gyroscope     → termux-sensor gyroscope     (real rad/s)
  step_counter  → termux-sensor step_counter  (real cumulative steps)

Feature vector built from real accelerometer+gyroscope data.
Location matching uses cosine similarity against learned real signatures.
If accelerometer unavailable: activity = "unavailable", location = null.

Also contains TemporalTextureEngine (fuses seismic + EM + sonar).
"""

import json, logging, math, subprocess, threading, time
from collections import deque
from pathlib import Path

log = logging.getLogger("Kinesthetic")

POLL_HZ          = 10
SIGNATURE_WINDOW = 6.0
WINDOW_N         = int(SIGNATURE_WINDOW * POLL_HZ)   # 60 samples
N_FEATURES       = 12
MAX_SIGNATURES   = 200


def _run(cmd, timeout=5):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except FileNotFoundError: return -2, ""
    except subprocess.TimeoutExpired: return -3, ""
    except Exception: return -1, ""


def _parse(raw, name):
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


class KinestheticMemory:

    def __init__(self, cfg):
        self.cfg    = cfg
        self._running      = False
        self._callbacks    = []
        self._lock         = threading.RLock()
        self._latest       = {}
        self._history      = deque(maxlen=100)

        # Raw sensor buffers
        self._bx  = deque(maxlen=WINDOW_N * 3)
        self._by  = deque(maxlen=WINDOW_N * 3)
        self._bz  = deque(maxlen=WINDOW_N * 3)
        self._bgx = deque(maxlen=WINDOW_N * 3)
        self._bgy = deque(maxlen=WINDOW_N * 3)
        self._bgz = deque(maxlen=WINDOW_N * 3)

        # Learned location signatures
        self._locations    = {}
        self._learning     = None

        # Hardware state
        self._accel_ok     = None
        self._gyro_ok      = None
        self._step_ok      = None
        self._step_total   = None
        self._step_ts      = 0.0
        self._step_rate    = 0.0

        self._data_path = (Path(cfg.get("data_dir", "~")).expanduser()
                           / "kinesthetic_db.json")
        self._load()
        log.info(f"Kinesthetic ready — {len(self._locations)} locations (hardware only)")

    def subscribe(self, fn):
        self._callbacks.append(fn)
        return lambda: self._callbacks.remove(fn)

    def start(self):
        self._running = True
        threading.Thread(target=self._poll_accel,   daemon=True).start()
        threading.Thread(target=self._poll_gyro,    daemon=True).start()
        threading.Thread(target=self._poll_steps,   daemon=True).start()
        threading.Thread(target=self._analysis_loop,daemon=True).start()
        log.info("Kinesthetic running")

    def stop(self): self._running = False

    def start_learning(self, label):
        with self._lock:
            self._learning = label
            if label not in self._locations:
                self._locations[label] = []
        log.info(f"Learning: {label}")
        return {"learning": label}

    def stop_learning(self):
        with self._lock:
            label = self._learning
            count = len(self._locations.get(label, []))
            self._learning = None
        self._save()
        log.info(f"Stopped learning '{label}' — {count} signatures")
        return {"learned": label, "signature_count": count}

    def get_latest(self):
        with self._lock: return dict(self._latest)

    def list_locations(self):
        with self._lock:
            return [{"label": k, "signature_count": len(v)}
                    for k, v in self._locations.items()]

    def forget_location(self, label):
        with self._lock:
            removed = label in self._locations
            self._locations.pop(label, None)
        if removed: self._save()
        return {"forgotten": label, "success": removed}

    # ── polling ───────────────────────────────────────────────────────────────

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

    def _poll_steps(self):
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
                n        = len(self._bz)
                learning = self._learning
            if n < 8: continue
            try:
                with self._lock:
                    count = min(WINDOW_N, len(self._bz))
                    x  = list(self._bx)[-count:]
                    y  = list(self._by)[-count:]
                    z  = list(self._bz)[-count:]
                    gx = list(self._bgx)[-count:] if self._bgx else []
                    gy = list(self._bgy)[-count:] if self._bgy else []
                    gz = list(self._bgz)[-count:] if self._bgz else []
                    sr = self._step_rate

                feat     = self._extract(x, y, z, gx, gy, gz)
                match    = self._match(feat)
                activity = self._activity(z, sr)

                if learning:
                    with self._lock:
                        sigs = self._locations.setdefault(learning, [])
                        sigs.append(feat)
                        if len(sigs) > MAX_SIGNATURES:
                            self._locations[learning] = sigs[-MAX_SIGNATURES:]

                result = {
                    "ts":       time.time(),
                    "location": match,
                    "activity": activity,
                    "features": [round(f, 4) for f in feat[:6]],
                    "learning": learning,
                    "sensor_status": {
                        "accelerometer": "ok" if self._accel_ok else "unavailable",
                        "gyroscope":     "ok" if self._gyro_ok  else "unavailable",
                        "step_counter":  "ok" if self._step_ok  else "unavailable",
                    },
                }
                with self._lock:
                    self._latest = result
                    self._history.append(result)
                for cb in list(self._callbacks):
                    try: cb(result)
                    except Exception: pass
            except Exception as e:
                log.debug(f"Analysis: {e}")

    # ── features ─────────────────────────────────────────────────────────────

    def _extract(self, x, y, z, gx, gy, gz):
        """12 real features from accelerometer + gyroscope data."""
        n     = len(z)
        g_est = sum(z) / n
        dg    = [v - g_est for v in z]   # gravity-removed Z

        mean  = sum(dg) / n
        var   = sum((v - mean)**2 for v in dg) / n
        std   = math.sqrt(var)
        peak  = max(abs(v) for v in dg)

        jerk = [abs(dg[i+1] - dg[i]) for i in range(n-1)]
        jerk_rms = math.sqrt(sum(j**2 for j in jerk) / len(jerk)) if jerk else 0

        zcr = sum(1 for i in range(n-1) if (dg[i] >= 0) != (dg[i+1] >= 0)) / n

        sp_cent  = self._spectral_centroid(dg)
        lo, mi, hi = self._band_fracs(dg)

        # Gyroscope features
        if gx and gy and gz:
            g_mags = [math.sqrt(gx[i]**2 + gy[i]**2 + gz[i]**2)
                      for i in range(min(len(gx), len(gy), len(gz)))]
            g_std  = math.sqrt(sum((v - sum(g_mags)/len(g_mags))**2 for v in g_mags) / len(g_mags))
            g_peak = max(g_mags)
        else:
            g_std = g_peak = 0.0

        return [round(float(v), 6) for v in [
            std, peak, jerk_rms, zcr, sp_cent,
            lo, mi, hi, g_std, g_peak,
            std / (abs(mean) + 1e-9),
            lo / (hi + 1e-9),
        ]]

    def _activity(self, z, step_rate):
        """Classify from real accelerometer + step counter data."""
        if not self._accel_ok:
            return "unavailable"
        if len(z) < 4:
            return "unknown"

        g_est = sum(z) / len(z)
        dg    = [v - g_est for v in z]
        rms   = math.sqrt(sum(v**2 for v in dg) / len(dg)) * 1000

        if self._step_ok:
            if step_rate > 1.5: return "running"
            if step_rate > 0.3: return "walking"

        if rms < 2.0:  return "completely_still"
        if rms < 8.0:  return "still"
        if rms < 25.0: return "in_hand"
        return "active_motion"

    # ── matching ─────────────────────────────────────────────────────────────

    def _match(self, feat):
        with self._lock:
            locs = {k: list(v) for k, v in self._locations.items()}

        if not locs:
            return {"label": "unknown", "confidence": 0.0,
                    "known_locations": 0, "status": "no_locations_learned"}

        v_norm = math.sqrt(sum(f**2 for f in feat)) + 1e-9
        best_label, best_sim = "unknown", 0.0

        for label, sigs in locs.items():
            if not sigs: continue
            sims = []
            for sig in sigs[-30:]:
                s      = sig[:len(feat)]
                s_norm = math.sqrt(sum(f**2 for f in s)) + 1e-9
                sims.append(sum(a*b for a, b in zip(feat, s)) / (v_norm * s_norm))
            avg = sum(sims) / len(sims)
            if avg > best_sim:
                best_sim, best_label = avg, label

        # Confidence: meaningful only above 0.6 (below = noise-level similarity)
        if best_sim < 0.60:
            return {"label": "unknown", "confidence": 0.0,
                    "raw_similarity": round(best_sim, 3),
                    "known_locations": len(locs)}

        confidence = (best_sim - 0.60) / 0.40   # 0.60→0%, 1.0→100%
        return {
            "label":           best_label,
            "confidence":      round(min(1.0, confidence), 3),
            "raw_similarity":  round(best_sim, 3),
            "known_locations": len(locs),
        }

    # ── signal helpers ────────────────────────────────────────────────────────

    def _spectral_centroid(self, sig):
        n = len(sig)
        total, weighted = 0.0, 0.0
        for k in range(1, n//2 + 1):
            freq = k * POLL_HZ / n
            re   = sum(sig[j] * math.cos(2*math.pi*k*j/n) for j in range(n)) / n
            im   = sum(sig[j] * math.sin(2*math.pi*k*j/n) for j in range(n)) / n
            e    = re**2 + im**2
            total += e; weighted += freq * e
        return weighted / (total + 1e-9)

    def _band_fracs(self, sig):
        n = len(sig)
        lo = mi = hi = total = 0.0
        for k in range(1, n//2 + 1):
            freq = k * POLL_HZ / n
            re   = sum(sig[j] * math.cos(2*math.pi*k*j/n) for j in range(n)) / n
            im   = sum(sig[j] * math.sin(2*math.pi*k*j/n) for j in range(n)) / n
            e    = re**2 + im**2
            total += e
            if   freq < 1: lo  += e
            elif freq < 4: mi  += e
            else:           hi  += e
        total = total or 1e-9
        return lo/total, mi/total, hi/total

    # ── persistence ──────────────────────────────────────────────────────────

    def _save(self):
        try:
            self._data_path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock:
                data = {k: v[-50:] for k, v in self._locations.items()}
            self._data_path.write_text(json.dumps(data))
        except Exception as e:
            log.warning(f"Save: {e}")

    def _load(self):
        try:
            if self._data_path.exists():
                self._locations = json.loads(self._data_path.read_text())
        except Exception:
            self._locations = {}


# ── Temporal Texture Engine ───────────────────────────────────────────────────

SPACE_TYPES = {
    "empty_room":      {"seismic_rms_mg": (0, 3),  "em_density": (0, 5)},
    "occupied_office": {"seismic_rms_mg": (2, 20), "em_density": (5, 30)},
    "busy_cafe":       {"seismic_rms_mg": (5, 50), "em_density": (10, 50)},
    "transport":       {"seismic_rms_mg": (15, 200),"em_density": (3, 20)},
    "sleeping":        {"seismic_rms_mg": (0, 2),  "em_density": (1, 5)},
    "outdoors":        {"seismic_rms_mg": (3, 30), "em_density": (0, 4)},
}


class TemporalTextureEngine:

    def __init__(self, cfg):
        self.cfg        = cfg
        self._window    = deque(maxlen=300)
        self._latest    = {}
        self._callbacks = []
        self._lock      = threading.RLock()

    def subscribe(self, fn):
        self._callbacks.append(fn)
        return lambda: self._callbacks.remove(fn)

    def ingest(self, seismic, em, sonar):
        sample = {
            "ts":          time.time(),
            "seismic_rms": seismic.get("rms_mg", 0),
            "footsteps":   int(seismic.get("footstep", {}).get("detected", False)),
            "em_density":  em.get("rf_density", 0),
            "motion_aps":  em.get("motion", {}).get("affected_aps", 0),
            "em_motion":   int(em.get("motion", {}).get("detected", False)),
        }
        with self._lock:
            self._window.append(sample)
            if len(self._window) >= 5:
                result = self._analyze()
                self._latest = result
        for cb in list(self._callbacks):
            try: cb(self._latest)
            except Exception: pass

    def get_latest(self):
        with self._lock: return dict(self._latest)

    def _analyze(self):
        with self._lock:
            w = list(self._window)
        n = len(w)

        s_vals = [s["seismic_rms"] for s in w]
        e_vals = [s["em_density"]  for s in w]
        fp_rate = sum(s["footsteps"] for s in w) / max(1, n)
        em_rate = sum(s["em_motion"] for s in w) / max(1, n)

        avg_s = sum(s_vals) / len(s_vals) if s_vals else 0
        avg_e = sum(e_vals) / len(e_vals) if e_vals else 0

        aliveness = min(100, int(avg_s*0.5 + fp_rate*30 + em_rate*20 + avg_e*0.5))
        desc = ("dormant"    if aliveness < 10 else
                "very quiet" if aliveness < 25 else
                "quiet"      if aliveness < 40 else
                "moderate"   if aliveness < 60 else
                "active"     if aliveness < 80 else "very active")

        space, conf = self._classify(avg_s, avg_e)

        trend = "measuring"
        if n >= 10:
            h = n // 2
            ea = sum(s["seismic_rms"] for s in w[:h]) / h
            la = sum(s["seismic_rms"] for s in w[h:]) / (n - h)
            trend = ("busier"  if la > ea * 1.2 else
                     "quieter" if la < ea * 0.8 else "stable")

        return {
            "ts":               time.time(),
            "aliveness":        aliveness,
            "aliveness_desc":   desc,
            "space_type":       space,
            "space_confidence": round(conf, 3),
            "trend":            trend,
            "avg_seismic_mg":   round(avg_s, 2),
            "avg_rf_density":   round(avg_e, 1),
            "footstep_rate_hz": round(fp_rate, 3),
            "em_motion_rate":   round(em_rate, 3),
            "window_seconds":   n,
        }

    def _classify(self, seismic, em):
        scores = {}
        for space, ranges in SPACE_TYPES.items():
            s = 0.0
            for key, (lo, hi) in ranges.items():
                val = seismic if "seismic" in key else em
                rng = max(hi - lo, 1)
                s += 1.0 if lo <= val <= hi else max(0, 1 - abs(val-(lo+hi)/2) / rng)
            scores[space] = s / len(ranges)
        best = max(scores, key=scores.get)
        return best, scores[best]
