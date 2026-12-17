#!/usr/bin/env python3
"""
SENSOR MESH — Device Consciousness Layer
══════════════════════════════════════════
Continuously fuses 15+ sensor and signal streams into a single
"consciousness vector" that gives the system situational awareness.

Sensors polled via Termux:API (every 5s by default):
  Physical:   accelerometer, gyroscope, light, proximity, pressure, temperature
  Device:     battery %, charge rate, screen state, headphone, orientation
  Network:    WiFi SSID/RSSI, Bluetooth scan, cellular signal
  Computed:   activity (still/walking/running/driving), stress_index, focus_score

The consciousness state is published to all WebSocket clients and made
available to: GhostEngine (context), TriggerMatrix (condition eval),
EmotionEngine (cross-modal confirmation).
"""

import json, time, math, logging, threading, subprocess
from pathlib import Path
from collections import deque
from datetime import datetime

log = logging.getLogger("SensorMesh")


class SensorMesh:

    POLL_INTERVAL  = 5.0     # seconds between full sensor sweep
    ACCEL_WINDOW   = 20      # samples for motion detection

    def __init__(self, cfg: dict):
        self.cfg       = cfg
        self._state    = self._empty_state()
        self._lock     = threading.RLock()
        self._running  = False
        self._thread   = None
        self._accel_buf: deque = deque(maxlen=self.ACCEL_WINDOW)
        self._callbacks: list = []   # functions called on each state update

    # ── public ────────────────────────────────────────────────────────────────

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread  = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        log.info("Sensor mesh started")

    def stop(self):
        self._running = False

    def subscribe(self, fn):
        """Register callback(state_dict) — called every poll cycle."""
        self._callbacks.append(fn)
        return lambda: self._callbacks.remove(fn)

    def get_state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def get_context_for_ghost(self) -> dict:
        """Returns the subset of state relevant to GhostEngine context matching."""
        s = self.get_state()
        return {
            "hour":         datetime.utcnow().hour,
            "dow":          datetime.utcnow().weekday(),
            "activity":     s.get("activity", "unknown"),
            "battery_zone": self._battery_zone(s.get("battery_pct", 100)),
            "wifi_present": bool(s.get("wifi_ssid")),
            "light_level":  s.get("light_level", "unknown"),
            "stress":       s.get("stress_index", 0.5),
            "focus":        s.get("focus_score", 0.5),
        }

    # ── poll loop ─────────────────────────────────────────────────────────────

    def _loop(self):
        while self._running:
            try:
                self._sweep()
            except Exception as e:
                log.debug(f"Sensor sweep error: {e}")
            time.sleep(self.POLL_INTERVAL)

    def _sweep(self):
        new_state = self._empty_state()
        new_state["ts"] = datetime.utcnow().isoformat()

        # ── Battery ──────────────────────────────────────────────────────────
        bat = self._termux("termux-battery-status")
        if bat:
            new_state["battery_pct"]    = bat.get("percentage", -1)
            new_state["battery_status"] = bat.get("status", "")
            new_state["charging"]       = bat.get("status") in ("CHARGING","FULL")
            new_state["battery_temp"]   = bat.get("temperature", 0)
            new_state["plugged"]        = bat.get("plugged", "")

        # ── WiFi ─────────────────────────────────────────────────────────────
        wifi = self._termux("termux-wifi-connectioninfo")
        if wifi:
            new_state["wifi_ssid"]       = wifi.get("ssid", "")
            new_state["wifi_rssi"]       = wifi.get("rssi", -100)
            new_state["wifi_link_speed"] = wifi.get("link_speed_mbps", 0)
            new_state["wifi_ip"]         = wifi.get("ip", "")
            new_state["wifi_freq"]       = wifi.get("frequency_mhz", 0)

        # ── Sensors (accelerometer, light, proximity) ─────────────────────
        sensors = self._termux_sensors(["accelerometer", "light", "proximity",
                                         "gyroscope", "pressure", "temperature"])
        if sensors:
            # Accelerometer → motion / activity
            accel = sensors.get("accelerometer", {}).get("values", [])
            if len(accel) >= 3:
                magnitude = math.sqrt(sum(v**2 for v in accel))
                self._accel_buf.append(magnitude)
                new_state["accel_mag"]  = round(magnitude, 3)
                new_state["activity"]   = self._classify_activity(self._accel_buf)

            # Light sensor → environment awareness
            lux = sensors.get("light", {}).get("values", [None])[0]
            if lux is not None:
                new_state["lux"]         = round(lux, 1)
                new_state["light_level"] = (
                    "dark" if lux < 10 else
                    "dim"  if lux < 100 else
                    "indoor" if lux < 1000 else "bright"
                )

            # Proximity → phone in hand vs pocket
            prox = sensors.get("proximity", {}).get("values", [None])[0]
            if prox is not None:
                new_state["in_hand"] = prox < 5

            # Gyroscope → rotation rate
            gyro = sensors.get("gyroscope", {}).get("values", [])
            if gyro:
                rot_rate = math.sqrt(sum(v**2 for v in gyro))
                new_state["rotation_rate"] = round(rot_rate, 3)

            # Environment
            pressure = sensors.get("pressure", {}).get("values", [None])[0]
            temp     = sensors.get("temperature", {}).get("values", [None])[0]
            if pressure: new_state["pressure_hpa"] = round(pressure, 1)
            if temp:     new_state["ambient_temp_c"] = round(temp, 1)

        # ── Derived / computed signals ────────────────────────────────────────
        new_state["stress_index"] = self._compute_stress(new_state)
        new_state["focus_score"]  = self._compute_focus(new_state)

        with self._lock:
            self._state = new_state

        for cb in list(self._callbacks):
            try:
                cb(new_state)
            except Exception as e:
                log.debug(f"Sensor callback error: {e}")

    # ── activity classification ───────────────────────────────────────────────

    def _classify_activity(self, buf: deque) -> str:
        if len(buf) < 3:
            return "unknown"
        variance = self._variance(list(buf))
        mean     = sum(buf) / len(buf)
        if variance < 0.05 and 9 < mean < 11:
            return "still"
        if variance < 1.5:
            return "walking"
        if variance < 8:
            return "running"
        return "vehicle"

    @staticmethod
    def _variance(vals: list) -> float:
        if not vals: return 0
        m = sum(vals) / len(vals)
        return sum((v - m) ** 2 for v in vals) / len(vals)

    # ── derived scores ────────────────────────────────────────────────────────

    def _compute_stress(self, s: dict) -> float:
        """
        Heuristic stress index 0-1 based on:
        - High rotation rate (fidgeting)
        - Low battery + charging urgency
        - Late hour
        - High CPU (busy device)
        """
        score = 0.3   # baseline
        if s.get("rotation_rate", 0) > 2.0: score += 0.2
        bat = s.get("battery_pct", 100)
        if bat < 15 and not s.get("charging"): score += 0.25
        hour = datetime.utcnow().hour
        if hour >= 22 or hour < 6: score += 0.15
        return min(1.0, round(score, 2))

    def _compute_focus(self, s: dict) -> float:
        """
        Focus score 0-1:
        - Still + phone in hand → high focus
        - Walking + dark light → distracted
        - Phone in pocket → ambient
        """
        if not s.get("in_hand", False): return 0.3
        if s.get("activity") == "still": return 0.85
        if s.get("activity") == "walking": return 0.5
        return 0.4

    @staticmethod
    def _battery_zone(pct: int) -> str:
        if pct < 15:  return "critical"
        if pct < 30:  return "low"
        if pct < 70:  return "normal"
        return "high"

    # ── Termux:API helpers ────────────────────────────────────────────────────

    @staticmethod
    def _termux(cmd: str) -> dict | None:
        try:
            r = subprocess.run(cmd.split(), capture_output=True, text=True, timeout=4)
            if r.returncode == 0 and r.stdout.strip():
                return json.loads(r.stdout)
        except Exception:
            pass
        return None

    @staticmethod
    def _termux_sensors(names: list) -> dict | None:
        try:
            sensor_arg = ",".join(names)
            r = subprocess.run(
                ["termux-sensor", "-s", sensor_arg, "-n", "1"],
                capture_output=True, text=True, timeout=6
            )
            if r.returncode == 0:
                return json.loads(r.stdout)
        except Exception:
            pass
        return None

    @staticmethod
    def _empty_state() -> dict:
        return {
            "ts": "", "battery_pct": -1, "battery_status": "",
            "charging": False, "battery_temp": 0, "plugged": "",
            "wifi_ssid": "", "wifi_rssi": -100, "wifi_link_speed": 0,
            "wifi_ip": "", "wifi_freq": 0,
            "accel_mag": 0, "activity": "unknown", "lux": 0,
            "light_level": "unknown", "in_hand": False, "rotation_rate": 0,
            "pressure_hpa": 0, "ambient_temp_c": 0,
            "stress_index": 0.3, "focus_score": 0.5,
        }
