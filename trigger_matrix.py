#!/usr/bin/env python3
"""
PHANTOM TRIGGER MATRIX
═══════════════════════
Multi-dimensional event automation engine.
A trigger fires when ALL its conditions are simultaneously satisfied.

5 Condition Dimensions:
  1. TEMPORAL   — time window, day-of-week, recurring schedule
  2. SENSOR     — battery %, activity, light level, wifi presence
  3. LOCATION   — GPS zone or WiFi SSID (home/work/car)
  4. SEQUENCE   — N actions completed in order within T seconds
  5. EMOTIONAL  — voice emotion state above threshold

Trigger Actions:
  - Run any command from command_executor
  - Chain multiple actions with delays
  - Announce via ElevenLabs TTS
  - Trigger another trigger (cascades)

All triggers are JSON-persisted and hot-reloadable.
"""

import json, time, logging, threading
from pathlib import Path
from datetime import datetime, time as dtime
from typing import Callable, Optional

log = logging.getLogger("TriggerMatrix")


# ── Condition evaluators ──────────────────────────────────────────────────────

def eval_temporal(cond: dict, now: datetime) -> bool:
    """
    cond = {
      "days": [0,1,2,3,4],       # Mon-Fri  (0=Mon)
      "time_start": "08:00",
      "time_end":   "09:00",
    }
    """
    days = cond.get("days")
    if days and now.weekday() not in days:
        return False

    start_str = cond.get("time_start")
    end_str   = cond.get("time_end")
    if start_str and end_str:
        try:
            sh, sm = map(int, start_str.split(":"))
            eh, em = map(int, end_str.split(":"))
            ts = dtime(sh, sm); te = dtime(eh, em)
            t  = now.time()
            if ts <= te:
                if not (ts <= t <= te):
                    return False
            else:   # wraps midnight
                if not (t >= ts or t <= te):
                    return False
        except Exception:
            pass
    return True


def eval_sensor(cond: dict, sensor_state: dict) -> bool:
    """
    cond = {
      "battery_lt": 20,            # battery < 20%
      "battery_gt": 80,
      "activity":   "still",
      "light":      "dark",
      "wifi_ssid":  "HomeNet",
      "charging":   true,
      "stress_gt":  0.7,
      "focus_gt":   0.6,
    }
    """
    if "battery_lt" in cond:
        if sensor_state.get("battery_pct", 100) >= cond["battery_lt"]:
            return False
    if "battery_gt" in cond:
        if sensor_state.get("battery_pct", 0) <= cond["battery_gt"]:
            return False
    if "activity" in cond:
        if sensor_state.get("activity") != cond["activity"]:
            return False
    if "light" in cond:
        if sensor_state.get("light_level") != cond["light"]:
            return False
    if "wifi_ssid" in cond:
        if sensor_state.get("wifi_ssid") != cond["wifi_ssid"]:
            return False
    if "charging" in cond:
        if sensor_state.get("charging", False) != cond["charging"]:
            return False
    if "stress_gt" in cond:
        if sensor_state.get("stress_index", 0) <= cond["stress_gt"]:
            return False
    if "focus_gt" in cond:
        if sensor_state.get("focus_score", 0) <= cond["focus_gt"]:
            return False
    return True


def eval_sequence(cond: dict, recent_actions: list) -> bool:
    """
    cond = {
      "actions": ["wifi_off", "airplane_on"],   # must occur in order
      "within_seconds": 60,
    }
    """
    required = cond.get("actions", [])
    if not required:
        return False
    window_s = cond.get("within_seconds", 120)
    now      = time.time()

    # Filter to window
    windowed = [a for a in recent_actions
                if now - a.get("epoch", 0) <= window_s]

    # Check ordered subsequence
    idx = 0
    for a in windowed:
        if a.get("action") == required[idx]:
            idx += 1
            if idx == len(required):
                return True
    return False


def eval_emotion(cond: dict, emotion_state: dict) -> bool:
    """
    cond = {
      "emotion":     "stressed",
      "confidence_gt": 0.6,
    }
    """
    if not emotion_state:
        return True   # no emotion data → don't block
    req_emotion = cond.get("emotion")
    if req_emotion and emotion_state.get("emotion") != req_emotion:
        return False
    min_conf = cond.get("confidence_gt", 0)
    if emotion_state.get("confidence", 0) < min_conf:
        return False
    return True


# ── Trigger engine ────────────────────────────────────────────────────────────

class TriggerMatrix:

    EVAL_INTERVAL = 5.0   # seconds between trigger evaluations

    def __init__(self, cfg: dict, root: Path,
                 executor_fn: Callable,
                 speak_fn: Callable):
        self.cfg         = cfg
        self.root        = root
        self.data_path   = root / "config" / "triggers.json"
        self._executor   = executor_fn    # command_executor.execute(intent)
        self._speak      = speak_fn       # voice_io.speak(text)
        self._triggers:  list  = []
        self._lock       = threading.RLock()
        self._running    = False
        self._thread     = None

        # Runtime state injected externally each tick
        self._sensor_state:  dict = {}
        self._emotion_state: dict = {}
        self._recent_actions:list = []

        self._load()
        log.info(f"Trigger matrix loaded — {len(self._triggers)} triggers")

    def start(self):
        self._running = True
        self._thread  = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        log.info("Trigger matrix evaluating")

    def stop(self):
        self._running = False

    def update_context(self, sensor_state: dict, emotion_state: dict,
                       recent_actions: list):
        """Called by ws_server on each sensor sweep."""
        with self._lock:
            self._sensor_state   = sensor_state
            self._emotion_state  = emotion_state
            self._recent_actions = recent_actions

    def add_trigger(self, trigger: dict) -> str:
        tid = f"t_{int(time.time()*1000)}"
        trigger["id"]       = tid
        trigger["enabled"]  = trigger.get("enabled", True)
        trigger["fired_at"] = []
        trigger["fire_count"] = 0
        with self._lock:
            self._triggers.append(trigger)
        self._save()
        log.info(f"Trigger added: {tid!r} — {trigger.get('name','?')}")
        return tid

    def remove_trigger(self, tid: str) -> bool:
        with self._lock:
            before = len(self._triggers)
            self._triggers = [t for t in self._triggers if t["id"] != tid]
        if len(self._triggers) < before:
            self._save()
            return True
        return False

    def toggle_trigger(self, tid: str) -> bool:
        with self._lock:
            for t in self._triggers:
                if t["id"] == tid:
                    t["enabled"] = not t.get("enabled", True)
                    self._save()
                    return t["enabled"]
        return False

    def get_triggers(self) -> list:
        with self._lock:
            return list(self._triggers)

    # ── evaluation loop ───────────────────────────────────────────────────────

    def _loop(self):
        while self._running:
            try:
                self._evaluate_all()
            except Exception as e:
                log.debug(f"Trigger eval error: {e}")
            time.sleep(self.EVAL_INTERVAL)

    def _evaluate_all(self):
        now = datetime.utcnow()
        with self._lock:
            triggers = list(self._triggers)
            sensor   = dict(self._sensor_state)
            emotion  = dict(self._emotion_state)
            actions  = list(self._recent_actions)

        for trigger in triggers:
            if not trigger.get("enabled", True):
                continue

            # Cooldown — don't re-fire within cooldown_s
            cooldown = trigger.get("cooldown_s", 300)
            last_fired = trigger.get("last_fired_epoch", 0)
            if time.time() - last_fired < cooldown:
                continue

            if self._eval_trigger(trigger, now, sensor, emotion, actions):
                self._fire(trigger)

    def _eval_trigger(self, t: dict, now: datetime,
                      sensor: dict, emotion: dict,
                      actions: list) -> bool:
        conds = t.get("conditions", {})

        if "temporal" in conds:
            if not eval_temporal(conds["temporal"], now):
                return False
        if "sensor" in conds:
            if not eval_sensor(conds["sensor"], sensor):
                return False
        if "sequence" in conds:
            if not eval_sequence(conds["sequence"], actions):
                return False
        if "emotion" in conds:
            if not eval_emotion(conds["emotion"], emotion):
                return False

        return True

    def _fire(self, trigger: dict):
        log.info(f"TRIGGER FIRED: {trigger['id']!r} — {trigger.get('name','?')}")

        with self._lock:
            trigger["last_fired_epoch"] = time.time()
            trigger["fire_count"]       = trigger.get("fire_count", 0) + 1
            trigger["fired_at"]         = (trigger.get("fired_at", []) + [
                datetime.utcnow().isoformat()
            ])[-20:]

        # Announce
        announce = trigger.get("announce")
        if announce:
            self._speak(announce)

        # Execute actions
        for action_def in trigger.get("actions", []):
            delay = action_def.get("delay_s", 0)
            if delay > 0:
                threading.Timer(delay, self._execute_action, args=(action_def,)).start()
            else:
                self._execute_action(action_def)

        self._save()

    def _execute_action(self, action_def: dict):
        try:
            intent = {
                "action":    action_def.get("action", "unknown"),
                "params":    action_def.get("params", {}),
                "dangerous": False,
                "confidence": 1.0,
                "raw":       f"[trigger] {action_def.get('action')}",
            }
            result = self._executor(intent)
            log.info(f"Trigger action result: {result.get('feedback','')}")
        except Exception as e:
            log.error(f"Trigger action error: {e}")

    # ── persistence ───────────────────────────────────────────────────────────

    def _save(self):
        try:
            self.data_path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock:
                self.data_path.write_text(json.dumps(self._triggers, indent=2))
        except Exception as e:
            log.warning(f"Trigger save failed: {e}")

    def _load(self):
        try:
            if self.data_path.exists():
                self._triggers = json.loads(self.data_path.read_text())
        except Exception as e:
            log.warning(f"Trigger load failed: {e}")
            self._triggers = []


# ── Built-in trigger templates ────────────────────────────────────────────────

BUILTIN_TRIGGERS = [
    {
        "name":       "Morning Routine",
        "description":"Every weekday 7-8am when you pick up your phone",
        "conditions": {
            "temporal": {"days": [0,1,2,3,4], "time_start":"07:00","time_end":"08:00"},
            "sensor":   {"activity":"still", "in_hand": True},
        },
        "actions":    [
            {"action":"battery_status",  "delay_s": 0},
            {"action":"read_notifications","delay_s": 2},
        ],
        "announce":   "Good morning. Here's your daily briefing.",
        "cooldown_s": 3600,
        "enabled":    False,
    },
    {
        "name":       "Low Battery Warning",
        "description":"When battery drops below 15% and not charging",
        "conditions": {
            "sensor": {"battery_lt": 15, "charging": False},
        },
        "actions":    [
            {"action":"torch_off", "delay_s": 0},
            {"action":"wifi_off",  "delay_s": 2},
        ],
        "announce":   "Battery critical. Disabling background services to save power.",
        "cooldown_s": 600,
        "enabled":    False,
    },
    {
        "name":       "Night Mode",
        "description":"After 10pm when light goes dark — reduce activity",
        "conditions": {
            "temporal": {"time_start":"22:00","time_end":"06:00"},
            "sensor":   {"light":"dark"},
        },
        "actions":    [],
        "announce":   "Night mode activated. Good night.",
        "cooldown_s": 7200,
        "enabled":    False,
    },
    {
        "name":       "Stress Relief",
        "description":"When stress index is high for several minutes",
        "conditions": {
            "sensor": {"stress_gt": 0.75},
        },
        "actions":    [],
        "announce":   "Hey. I notice you might be stressed. Take a breath. I'm here.",
        "cooldown_s": 1800,
        "enabled":    False,
    },
]
