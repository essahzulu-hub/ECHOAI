#!/usr/bin/env python3
"""
SONAR ENGINE — Real Hardware Only
No simulation. No fake distances. Null when sensor unavailable.

Real sensors:
  proximity  → termux-sensor proximity  (IR rangefinder, cm)
  light      → termux-sensor light      (ambient lux)
  microphone → termux-microphone-record (SPL in dB)
"""

import json, logging, math, os, struct, subprocess, tempfile, threading, time
from collections import deque
from pathlib import Path

log = logging.getLogger("Sonar")
INTERVAL_S  = 2.0
MAX_RANGE_M = 8.0


def _run(cmd, timeout=6):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except FileNotFoundError: return -2, ""
    except subprocess.TimeoutExpired: return -3, ""
    except Exception: return -1, ""


def _parse_sensor(raw, name):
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


class SonarEngine:
    def __init__(self, cfg):
        self.cfg      = cfg
        self.interval = cfg.get("sonar_interval_s", INTERVAL_S)
        self._running   = False
        self._callbacks = []
        self._lock      = threading.Lock()
        self._latest    = {}
        self._history   = deque(maxlen=50)
        self._prox_ok   = None
        self._light_ok  = None
        self._mic_ok    = None
        self._prox_buf  = deque(maxlen=8)
        self._spl_buf   = deque(maxlen=4)
        log.info("Sonar engine ready (hardware only — no simulation)")

    def subscribe(self, fn):
        self._callbacks.append(fn)
        return lambda: self._callbacks.remove(fn)

    def start(self):
        self._running = True
        threading.Thread(target=self._loop, daemon=True).start()

    def stop(self): self._running = False

    def measure_once(self): return self._measure()

    def get_latest(self):
        with self._lock: return dict(self._latest)

    def get_history(self):
        with self._lock: return list(self._history)

    def _loop(self):
        while self._running:
            try:
                result = self._measure()
                with self._lock:
                    self._latest = result
                    self._history.append(result)
                for cb in list(self._callbacks):
                    try: cb(result)
                    except Exception: pass
            except Exception as e:
                log.debug(f"Sonar loop: {e}")
            time.sleep(self.interval)

    def _measure(self):
        prox  = self._read_proximity()
        light = self._read_light()
        spl   = self._read_spl()

        nearest_m  = prox.get("distance_m")
        confidence = prox.get("confidence", 0.0)
        material   = "unknown"
        echoes     = []

        if nearest_m is not None:
            material = self._classify_material(nearest_m, spl.get("spl_db"))
            echoes.append({
                "distance_m": nearest_m,
                "amplitude":  round(confidence, 3),
                "confidence": round(confidence, 3),
                "travel_ms":  round(nearest_m * 2 / 343 * 1000, 3),
                "material":   material,
            })

        return {
            "ts":         time.time(),
            "echoes":     echoes,
            "nearest_m":  nearest_m,
            "material":   material,
            "confidence": confidence,
            "clear_path": nearest_m is None or nearest_m > 1.5,
            "trend":      prox.get("trend", "unknown"),
            "room": {
                "spl_db":      spl.get("spl_db"),
                "lux":         light.get("lux"),
                "light_level": light.get("light_level", "unknown"),
            },
            "sensor_status": {
                "proximity":  prox.get("status",  "unavailable"),
                "light":      light.get("status", "unavailable"),
                "microphone": spl.get("status",   "unavailable"),
            },
        }

    def _read_proximity(self):
        if self._prox_ok is False:
            return {"status": "unavailable", "distance_m": None, "confidence": 0.0}

        rc, raw = _run(["termux-sensor", "-s", "proximity", "-n", "1"], timeout=5)

        if rc == -2:
            self._prox_ok = False
            return {"status": "not_installed", "distance_m": None, "confidence": 0.0}
        if rc != 0 or not raw:
            if self._prox_ok is None:
                self._prox_ok = False
                log.info("Proximity sensor: unavailable")
            return {"status": f"error_{rc}", "distance_m": None, "confidence": 0.0}

        vals = _parse_sensor(raw, "proximity")
        if not vals:
            self._prox_ok = False
            return {"status": "parse_failed", "distance_m": None, "confidence": 0.0}

        self._prox_ok = True
        raw_val = float(vals[0])
        self._prox_buf.append(raw_val)

        # Detect binary sensor (only 0.0 and one other value)
        if len(self._prox_buf) >= 4:
            unique = set(round(v, 1) for v in self._prox_buf)
            if len(unique) <= 2:
                near = raw_val < 3.0
                return {
                    "status":     "ok_binary",
                    "distance_m": 0.04 if near else None,
                    "raw_cm":     raw_val,
                    "near":       near,
                    "confidence": 0.95 if near else 0.0,
                    "trend":      "near" if near else "far",
                }

        avg_cm = sum(self._prox_buf) / len(self._prox_buf)
        dist_m = round(min(MAX_RANGE_M, max(0.01, avg_cm / 100.0)), 4)

        trend = "stable"
        buf = list(self._prox_buf)
        if len(buf) >= 4:
            first = sum(buf[:len(buf)//2]) / (len(buf)//2)
            last  = sum(buf[len(buf)//2:]) / (len(buf) - len(buf)//2)
            if   last < first * 0.80: trend = "approaching"
            elif last > first * 1.25: trend = "receding"

        return {
            "status": "ok", "distance_m": dist_m,
            "raw_cm": round(raw_val, 2), "avg_cm": round(avg_cm, 2),
            "trend": trend, "confidence": 0.92,
        }

    def _read_light(self):
        if self._light_ok is False:
            return {"status": "unavailable"}

        rc, raw = _run(["termux-sensor", "-s", "light", "-n", "1"], timeout=5)
        if rc == -2:
            self._light_ok = False
            return {"status": "not_installed"}
        if rc != 0 or not raw:
            if self._light_ok is None:
                self._light_ok = False
            return {"status": f"error_{rc}"}

        vals = _parse_sensor(raw, "light")
        if not vals:
            self._light_ok = False
            return {"status": "parse_failed"}

        self._light_ok = True
        lux = float(vals[0])
        level = ("dark" if lux < 5 else "dim" if lux < 50 else
                 "indoor" if lux < 500 else "bright" if lux < 5000 else "sunlight")
        return {"status": "ok", "lux": round(lux, 1), "light_level": level}

    def _read_spl(self):
        if self._mic_ok is False:
            return {"status": "unavailable"}

        tmp = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                tmp = f.name

            rc = subprocess.run(
                ["termux-microphone-record",
                 "-l", "1", "-f", "wav", "-r", "16000", "-c", "1", "-o", tmp],
                capture_output=True, timeout=8
            ).returncode

            if rc != 0 or not Path(tmp).exists() or Path(tmp).stat().st_size < 500:
                if self._mic_ok is None:
                    self._mic_ok = False
                    log.info("Microphone: unavailable")
                return {"status": f"record_failed_{rc}"}

            pcm = Path(tmp).read_bytes()[44:]
            if len(pcm) < 64:
                return {"status": "empty_audio"}

            n = len(pcm) // 2
            samples = [struct.unpack_from('<h', pcm, i * 2)[0] / 32768.0
                       for i in range(min(n, 16000))]
            rms    = math.sqrt(sum(s ** 2 for s in samples) / len(samples))
            spl_db = round(20 * math.log10(rms) + 90.0, 1) if rms > 1e-9 else 0.0

            self._spl_buf.append(spl_db)
            avg_spl  = round(sum(self._spl_buf) / len(self._spl_buf), 1)
            self._mic_ok = True
            return {"status": "ok", "spl_db": avg_spl, "rms": round(rms, 6)}

        except Exception as e:
            log.debug(f"SPL: {e}")
            return {"status": f"error: {str(e)[:50]}"}
        finally:
            if tmp:
                try: os.unlink(tmp)
                except Exception: pass

    @staticmethod
    def _classify_material(dist_m, spl_db):
        if dist_m < 0.05: return "hard_wall"
        if dist_m < 0.2:
            return "glass_wood" if spl_db and spl_db > 55 else "hard_wall"
        if dist_m < 0.6:
            return "soft_furnishing" if spl_db and spl_db < 40 else "glass_wood"
        if dist_m < 2.0: return "mixed"
        return "open_space"
