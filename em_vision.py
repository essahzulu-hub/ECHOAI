#!/usr/bin/env python3
"""
EM VISION ENGINE — Real Hardware Only
No simulation. No sinusoidal drift. No fake AP lists.

Real sources:
  termux-wifi-scaninfo       → real RSSI per visible AP
  termux-wifi-connectioninfo → real connected AP RSSI (fallback)
  termux-bluetooth-scan      → real nearby BT devices + RSSI

Motion detection: RSSI variance across multiple APs over time.
Location fingerprinting: match real RF snapshots to learned fingerprints.

When WiFi APIs fail: ap_count=0, motion=not_detected, data_source=unavailable.
No fake data is ever injected.
"""

import json, logging, math, subprocess, threading, time
from collections import defaultdict, deque
from pathlib import Path

log = logging.getLogger("EMVision")

SCAN_INTERVAL_S  = 3.0
BT_SCAN_INTERVAL = 30.0
HISTORY_WINDOW   = 8       # samples (~24s) before variance meaningful
MOTION_THRESHOLD = 1.5     # dBm std-dev = motion detected
FINGERPRINT_DIST = 8.0
MATCH_THRESHOLD  = 0.55


def _run(cmd, timeout=10):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except FileNotFoundError: return -2, ""
    except subprocess.TimeoutExpired: return -3, ""
    except Exception: return -1, ""


class EMVisionEngine:

    def __init__(self, cfg):
        self.cfg           = cfg
        self._running      = False
        self._callbacks    = []
        self._lock         = threading.RLock()
        self._latest       = {}
        self._ap_history   = defaultdict(lambda: deque(maxlen=HISTORY_WINDOW))
        self._bt_devices   = []
        self._fingerprints = {}
        self._fp_path      = (Path(cfg.get("data_dir", "~")).expanduser()
                              / "em_fingerprints.json")
        # Sensor availability
        self._wifi_scan_ok = None   # termux-wifi-scaninfo
        self._wifi_conn_ok = None   # termux-wifi-connectioninfo (fallback)
        self._bt_ok        = None

        self._load_fingerprints()
        log.info("EM Vision engine ready (hardware only — no simulation)")

    def subscribe(self, fn):
        self._callbacks.append(fn)
        return lambda: self._callbacks.remove(fn)

    def start(self):
        self._running = True
        threading.Thread(target=self._loop,    daemon=True).start()
        threading.Thread(target=self._bt_loop, daemon=True).start()
        log.info("EM Vision scanning")

    def stop(self): self._running = False

    def learn_location(self, label):
        with self._lock:
            current = {b: sum(h)/len(h)
                       for b, h in self._ap_history.items() if len(h) > 2}
        if not current:
            return {"learned": None, "error": "no_ap_data_yet"}
        self._fingerprints[label] = current
        self._save_fingerprints()
        log.info(f"Learned location '{label}' ({len(current)} APs)")
        return {"learned": label, "ap_count": len(current)}

    def recognize_location(self):
        with self._lock:
            current = {b: sum(h)/len(h)
                       for b, h in self._ap_history.items() if len(h) > 2}

        if not self._fingerprints or not current:
            return {"label": "unknown", "confidence": 0.0, "score_db": 0.0}

        best_label = "unknown"
        best_score = None
        for label, fp in self._fingerprints.items():
            shared = set(current.keys()) & set(fp.keys())
            if not shared: continue
            score = (sum(abs(current[b] - fp[b]) for b in shared) / len(shared)
                     + (len(fp) - len(shared)) * 5.0)
            if best_score is None or score < best_score:
                best_score = score
                best_label = label

        if best_score is None:
            return {"label": "unknown", "confidence": 0.0, "score_db": 0.0}

        confidence = max(0.0, 1.0 - best_score / FINGERPRINT_DIST)
        return {
            "label":      best_label if confidence > MATCH_THRESHOLD else "unknown",
            "confidence": round(confidence, 3),
            "score_db":   round(best_score, 2),
        }

    def get_latest(self):
        with self._lock: return dict(self._latest)

    # ── scan loops ────────────────────────────────────────────────────────────

    def _loop(self):
        while self._running:
            try:
                wifi = self._scan_wifi()
                with self._lock:
                    bt = list(self._bt_devices)
                result = self._analyze(wifi, bt)
                with self._lock:
                    self._latest = result
                for cb in list(self._callbacks):
                    try: cb(result)
                    except Exception: pass
            except Exception as e:
                log.debug(f"EM loop: {e}")
            time.sleep(SCAN_INTERVAL_S)

    def _bt_loop(self):
        time.sleep(5)
        while self._running:
            try:
                devices = self._scan_bt()
                with self._lock:
                    self._bt_devices = devices
            except Exception as e:
                log.debug(f"BT loop: {e}")
            time.sleep(BT_SCAN_INTERVAL)

    # ── WiFi scanning ─────────────────────────────────────────────────────────

    def _scan_wifi(self):
        # Method 1: full scan (all visible APs)
        if self._wifi_scan_ok is not False:
            rc, raw = _run(["termux-wifi-scaninfo"], timeout=10)
            if rc == 0 and raw:
                try:
                    data = json.loads(raw)
                    if isinstance(data, list) and data:
                        self._wifi_scan_ok = True
                        with self._lock:
                            for ap in data:
                                b = ap.get("bssid", "")
                                r = ap.get("rssi", -100)
                                if b: self._ap_history[b].append(float(r))
                        return data
                except Exception as e:
                    log.debug(f"wifi-scaninfo parse: {e}")
            if rc == -2:
                self._wifi_scan_ok = False
                log.info("termux-wifi-scaninfo: not installed")
            elif self._wifi_scan_ok is None and rc != 0:
                self._wifi_scan_ok = False
                log.info(f"termux-wifi-scaninfo unavailable (rc={rc})")

        # Method 2: single connected AP (always present when connected)
        if self._wifi_conn_ok is not False:
            rc, raw = _run(["termux-wifi-connectioninfo"], timeout=6)
            if rc == 0 and raw:
                try:
                    d = json.loads(raw)
                    rssi  = d.get("rssi")
                    bssid = d.get("bssid") or "connected"
                    ssid  = d.get("ssid", "")
                    freq  = d.get("frequency_mhz", 0)
                    if rssi is not None and int(rssi) != -100:
                        self._wifi_conn_ok = True
                        with self._lock:
                            self._ap_history[bssid].append(float(rssi))
                        return [{"bssid": bssid, "ssid": ssid,
                                 "rssi": rssi, "frequency_mhz": freq}]
                except Exception as e:
                    log.debug(f"wifi-connectioninfo parse: {e}")
            if rc == -2:
                self._wifi_conn_ok = False
                log.info("termux-wifi-connectioninfo: not installed")
            elif self._wifi_conn_ok is None and rc != 0:
                self._wifi_conn_ok = False

        # Both unavailable — return empty, log once
        if self._wifi_scan_ok is False and self._wifi_conn_ok is False:
            if not hasattr(self, '_wifi_logged'):
                self._wifi_logged = True
                log.warning("WiFi APIs unavailable — EM Vision has no data source")
        return []

    def _scan_bt(self):
        if self._bt_ok is False: return []
        rc, raw = _run(["termux-bluetooth-scan"], timeout=12)
        if rc == 0 and raw:
            try:
                data = json.loads(raw)
                if isinstance(data, list):
                    self._bt_ok = True
                    return data
            except Exception: pass
        if rc == -2:
            self._bt_ok = False
            log.info("termux-bluetooth-scan: not installed")
        elif self._bt_ok is None and rc != 0:
            self._bt_ok = False
            log.info(f"Bluetooth scan unavailable (rc={rc})")
        return []

    # ── analysis ─────────────────────────────────────────────────────────────

    def _analyze(self, wifi_scan, bt_scan):
        ap_stats = []
        with self._lock:
            for bssid, hist in self._ap_history.items():
                if len(hist) < 2: continue
                vals     = list(hist)
                mean_r   = sum(vals) / len(vals)
                variance = sum((v - mean_r)**2 for v in vals) / len(vals)
                std_r    = math.sqrt(variance)
                cur      = next((a for a in wifi_scan if a.get("bssid") == bssid), None)
                ap_stats.append({
                    "bssid":            bssid,
                    "ssid":             cur.get("ssid", "?") if cur else "?",
                    "mean_rssi":        round(mean_r, 1),
                    "std_rssi":         round(std_r, 2),
                    "variance":         round(variance, 2),
                    "samples":          len(vals),
                    "freq_mhz":         cur.get("frequency_mhz", 0) if cur else 0,
                    "band":             ("5GHz" if (cur or {}).get("frequency_mhz", 0) > 4000
                                         else "2.4GHz"),
                    "motion_indicator": std_r > MOTION_THRESHOLD,
                })

        motion   = self._detect_motion(ap_stats)
        topology = self._build_topology(ap_stats)
        location = self.recognize_location()

        data_src = ("real"    if self._wifi_scan_ok is True else
                    "partial" if self._wifi_conn_ok is True  else
                    "unavailable")

        return {
            "ts":          time.time(),
            "ap_count":    len(ap_stats),
            "bt_count":    len(bt_scan),
            "rf_density":  len(ap_stats) + len(bt_scan),
            "ap_stats":    ap_stats[:20],
            "bt_devices":  bt_scan[:10],
            "motion":      motion,
            "location":    location,
            "weak_aps":    sum(1 for a in ap_stats if -90 <= a["mean_rssi"] <= -75),
            "topology":    topology,
            "strongest_ap":({"ssid": max(ap_stats, key=lambda a: a["mean_rssi"])["ssid"],
                             "rssi": max(ap_stats, key=lambda a: a["mean_rssi"])["mean_rssi"]}
                            if ap_stats else None),
            "data_source": data_src,
        }

    def _detect_motion(self, ap_stats):
        motion_aps = [a for a in ap_stats if a["motion_indicator"]]
        if not motion_aps:
            # Report highest variance even below threshold (no invented motion)
            if ap_stats:
                max_std = max(a["std_rssi"] for a in ap_stats)
                return {"detected": False, "confidence": 0.0, "intensity": "none",
                        "affected_aps": 0,
                        "description": f"still (max variance {max_std:.1f}dB)"}
            return {"detected": False, "confidence": 0.0, "intensity": "none",
                    "affected_aps": 0, "description": "no_ap_data"}

        avg_var    = sum(a["variance"] for a in motion_aps) / len(motion_aps)
        confidence = min(1.0, len(motion_aps) / max(1, len(ap_stats)) * 2)
        intensity  = ("strong" if avg_var > 10 else
                      "moderate" if avg_var > 3 else "weak")
        return {
            "detected":     True,
            "confidence":   round(confidence, 3),
            "intensity":    intensity,
            "affected_aps": len(motion_aps),
            "description":  f"{intensity} motion ({len(motion_aps)} APs above {MOTION_THRESHOLD}dB threshold)",
        }

    def _build_topology(self, ap_stats):
        zones = {"same_room": [], "adjacent": [], "through_wall": [], "far": []}
        for a in ap_stats:
            r = a["mean_rssi"]
            if   r >= -65: zones["same_room"].append(a["ssid"])
            elif r >= -75: zones["adjacent"].append(a["ssid"])
            elif r >= -85: zones["through_wall"].append(a["ssid"])
            else:           zones["far"].append(a["ssid"])
        return {
            "zones":    {k: len(v) for k, v in zones.items()},
            "room_aps": zones["same_room"][:3],
        }

    def _save_fingerprints(self):
        try:
            self._fp_path.parent.mkdir(parents=True, exist_ok=True)
            self._fp_path.write_text(json.dumps(self._fingerprints, indent=2))
        except Exception as e:
            log.warning(f"Fingerprint save: {e}")

    def _load_fingerprints(self):
        try:
            if self._fp_path.exists():
                self._fingerprints = json.loads(self._fp_path.read_text())
        except Exception:
            self._fingerprints = {}
