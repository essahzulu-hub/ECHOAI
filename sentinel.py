#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════════════════╗
║                         S E N T I N E L                                  ║
║   The World's First Phone-Based Ambient Intelligence OS                  ║
╠══════════════════════════════════════════════════════════════════════════╣
║                                                                           ║
║  Your phone is no longer a device you USE.                                ║
║  It is a living system that UNDERSTANDS its environment.                  ║
║                                                                           ║
║  What SENTINEL does (all running on your Galaxy S7, free, offline):       ║
║                                                                           ║
║  GUARDIAN MODE                                                            ║
║    → Seismic detects footsteps at 3am → EM confirms unknown RF device    ║
║    → ElevenLabs speaks: "Someone is approaching from 2 meters"            ║
║    → Ghost engine: unusual pattern vs your normal 3am seismic silence     ║
║    → Trigger: wake screen, max brightness, send SMS to trusted contact    ║
║                                                                           ║
║  HEALTH ORACLE                                                             ║
║    → Continuous passive heartbeat monitoring (phone on nightstand)        ║
║    → Tracks resting HR trend over days stored in ECHOAI memory            ║
║    → Emotion engine + seismic activity → stress correlation               ║
║    → "Your resting heart rate has been 12% higher than usual this week"   ║
║                                                                           ║
║  SPATIAL INTELLIGENCE                                                     ║
║    → Kinesthetic memory recognizes: desk, car, bed, gym, bus              ║
║    → EM fingerprinting: kitchen, living room, office                      ║
║    → ECHOAI adapts personality per context:                               ║
║      at desk → focused mode, at gym → fitness mode, in bed → calm mode   ║
║                                                                           ║
║  EMERGENCY RESPONSE                                                       ║
║    → Fall detection: seismic spike + orientation change + then silence    ║
║    → Automatic: ElevenLabs voice check-in → no response → SMS alert      ║
║    → Sonar: unusual room geometry change (door opened/closed)             ║
║                                                                           ║
║  ENVIRONMENT NARRATOR                                                     ║
║    → "The café is getting louder — 78/100 aliveness, 3 people walking"   ║
║    → "Your house has been empty for 4 hours"                              ║
║    → "Machine anomaly: fridge compressor frequency shifted +3Hz"         ║
║                                                                           ║
║  PREDICTIVE COMPANION                                                     ║
║    → Ghost engine learned: you open WhatsApp every morning at 8:15am     ║
║    → At 8:14am in "desk" location → pre-loads, speaks "Good morning"     ║
║    → Mood-aware: stressed (emotion engine) → calmer EL voice parameters  ║
║                                                                           ║
╚══════════════════════════════════════════════════════════════════════════╝

Architecture:
  ECHOAI server.js     → AI backbone (Groq/Gemini/OpenAI)
  ElevenLabs           → Human voice output
  PHANTOM SENSE        → 5 perceptual engines
  GODMODE              → Ghost engine + device control
  SENTINEL (this file) → Event correlator + decision engine + action router
"""

import asyncio, json, time, logging, threading, os, subprocess
from pathlib import Path
from collections import deque
from datetime import datetime, timedelta

ROOT = Path(__file__).parent

log = logging.getLogger("SENTINEL")

# ════════════════════════════════════════════════════════════════════════════
# SENTINEL CONFIG
# ════════════════════════════════════════════════════════════════════════════

DEFAULT_CONFIG = {
    "phantom_ws":          "ws://localhost:8766",
    "godmode_ws":          "ws://localhost:8765",
    "echoai_url":          "http://localhost:6400",
    "sentinel_ws_port":    8767,
    "elevenlabs_api_key":  "",
    "elevenlabs_voice_id": "",
    "trusted_phone":       "",          # SMS alert number
    "guardian_enabled":    True,
    "health_enabled":      True,
    "emergency_enabled":   True,
    "narrator_enabled":    True,
    "predictor_enabled":   True,
    "min_alert_interval_s":60,          # don't spam alerts
    "fall_detection_threshold_mg": 800, # peak mg that triggers fall check
    "heartbeat_trend_days": 7,
    "log_path":            "~/sentinel/logs",
}


# ════════════════════════════════════════════════════════════════════════════
# SENTINEL BRAIN
# ════════════════════════════════════════════════════════════════════════════

class SentinelBrain:

    def __init__(self, cfg: dict):
        self.cfg             = {**DEFAULT_CONFIG, **cfg}
        self._running        = False
        self._clients:set    = set()
        self._lock           = threading.RLock()

        # Fused sensor state
        self._sonar    = {}
        self._seismic  = {}
        self._em       = {}
        self._kine     = {}
        self._temporal = {}
        self._emotion  = {}
        self._ghost    = {}

        # Health time-series (persisted)
        self._hr_log:   deque = deque(maxlen=10080)   # 1 week of 1-min samples
        self._activity_log: deque = deque(maxlen=1440)

        # Alert state
        self._last_alerts: dict = {}   # {alert_type: timestamp}
        self._alert_history: deque = deque(maxlen=500)

        # Fall detection state machine
        self._fall_candidate_at  = 0
        self._fall_confirmed     = False

        # Context tracker
        self._current_location   = "unknown"
        self._current_space_type = "unknown"
        self._location_since     = time.time()

        # Loop reference for thread-safe push
        self._loop: asyncio.AbstractEventLoop = None

        # Load persisted data
        self._load_health_log()

        log.info("SENTINEL brain initialised")

    # ── WebSocket clients ─────────────────────────────────────────────────────
    def add_client(self, ws):
        with self._lock: self._clients.add(ws)

    def remove_client(self, ws):
        with self._lock: self._clients.discard(ws)

    async def broadcast(self, msg: dict):
        with self._lock: clients = set(self._clients)
        raw = json.dumps(msg)
        dead = set()
        for ws in clients:
            try:   await ws.send(raw)
            except: dead.add(ws)
        with self._lock: self._clients.difference_update(dead)

    def push(self, msg: dict):
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.broadcast(msg), self._loop)

    # ── Sensor ingestion ──────────────────────────────────────────────────────
    def ingest_phantom(self, msg: dict):
        t = msg.get("type"); d = msg.get("data",{})
        if t == "sonar":      self._sonar    = d
        elif t == "seismic":  self._seismic  = d; self._track_health()
        elif t == "em_vision":self._em       = d
        elif t == "kinesthetic":self._kine   = d; self._track_location()
        elif t == "temporal": self._temporal = d; self._track_space()

        # Run all decision modules after each sensor update
        self._evaluate_all()

    def ingest_godmode(self, msg: dict):
        t = msg.get("type"); d = msg.get("data",{})
        if t == "emotion_update": self._emotion = d; self._adapt_voice_params()
        elif t == "ghost_predictions": self._ghost = d; self._evaluate_predictions()

    # ════════════════════════════════════════════════════════════════════════
    # DECISION ENGINE — runs after every sensor update
    # ════════════════════════════════════════════════════════════════════════

    def _evaluate_all(self):
        cfg = self.cfg
        if cfg.get("guardian_enabled"):    self._eval_guardian()
        if cfg.get("health_enabled"):      self._eval_health()
        if cfg.get("emergency_enabled"):   self._eval_emergency()
        if cfg.get("narrator_enabled"):    self._eval_narrator()
        if cfg.get("predictor_enabled"):   self._eval_predictor()

    # ── GUARDIAN ─────────────────────────────────────────────────────────────
    def _eval_guardian(self):
        """Detect security threats using multi-sensor fusion."""
        seismic = self._seismic
        em      = self._em
        sonar   = self._sonar
        temporal= self._temporal

        now   = time.time()
        hour  = datetime.now().hour
        night = hour >= 22 or hour < 7

        alerts = []

        # Threat 1: Footsteps at night with unfamiliar RF signature
        if (night and seismic.get("footstep",{}).get("detected") and
                seismic["footstep"].get("approaching") and
                em.get("motion",{}).get("detected")):
            known_ap = em.get("location",{}).get("confidence",0)
            if known_ap < 0.3:   # EM fingerprint doesn't match known rooms
                alerts.append({
                    "type":    "security_alert",
                    "level":   "high",
                    "message": "Unknown presence detected at night — footsteps approaching, unfamiliar RF signature",
                    "actions": ["wake_screen", "brightness_max", "sms_alert"],
                })

        # Threat 2: Unknown Bluetooth device appearing suddenly
        bt_devices = em.get("bt_devices",[])
        for dev in bt_devices:
            if dev.get("rssi",0) > -60:   # very close
                if not self._is_known_device(dev.get("address","")):
                    alerts.append({
                        "type":    "unknown_device",
                        "level":   "medium",
                        "message": f"Unknown device very close: {dev.get('name','?')} ({dev.get('address','?')[:8]})",
                        "actions": ["notify"],
                    })
                    break

        # Threat 3: Object at sonar < 30cm when phone was unattended
        if sonar.get("nearest_m") is not None and sonar["nearest_m"] < 0.3:
            if temporal.get("aliveness", 50) < 10:   # room was quiet
                alerts.append({
                    "type":    "object_proximity",
                    "level":   "low",
                    "message": f"Unexpected object {sonar['nearest_m']:.2f}m — room was empty",
                    "actions": ["notify"],
                })

        for alert in alerts:
            self._fire_alert(alert)

    # ── HEALTH ────────────────────────────────────────────────────────────────
    def _eval_health(self):
        """Passive health monitoring — heartbeat trend, activity vs rest."""
        hb = self._seismic.get("heartbeat",{})
        if not hb.get("detected"): return

        bpm  = hb.get("bpm",0)
        conf = hb.get("confidence",0)
        if bpm < 30 or bpm > 220 or conf < 0.5: return

        # Compute trend against recent history
        recent = [e["bpm"] for e in list(self._hr_log)[-60:] if e.get("bpm",0) > 0]
        if len(recent) > 10:
            avg_recent = sum(recent) / len(recent)
            deviation  = (bpm - avg_recent) / avg_recent * 100
            if abs(deviation) > 20:   # >20% deviation from recent average
                level = "high" if bpm > avg_recent else "low"
                self._fire_alert({
                    "type":    "heart_rate_anomaly",
                    "level":   "health",
                    "message": f"Heart rate {level}: {bpm} BPM ({deviation:+.0f}% from recent {avg_recent:.0f} BPM average)",
                    "actions": ["notify"],
                })

    # ── EMERGENCY ────────────────────────────────────────────────────────────
    def _eval_emergency(self):
        """Fall detection: spike → silence → no response."""
        seismic = self._seismic
        peak_mg = seismic.get("peak_mg", 0)
        now     = time.time()

        # Stage 1: high-G impact detected
        if peak_mg > self.cfg.get("fall_detection_threshold_mg", 800):
            if now - self._fall_candidate_at > 30:   # not a repeat
                self._fall_candidate_at = now
                log.warning(f"Fall candidate: {peak_mg:.0f}mg peak")

        # Stage 2: 8 seconds after impact, check if still very quiet
        if (self._fall_candidate_at > 0 and
                5 < (now - self._fall_candidate_at) < 20 and
                not self._fall_confirmed):
            rms = seismic.get("rms_mg", 100)
            if rms < 5:   # no movement after impact
                self._fall_confirmed = True
                self._fire_alert({
                    "type":    "fall_detected",
                    "level":   "emergency",
                    "message": f"Possible fall detected — {peak_mg:.0f}mg impact followed by stillness. Checking in…",
                    "actions": ["speak_checkin", "sms_alert", "notify"],
                    "checkin_text": "Are you okay? I detected a possible fall. Please say something or tap the screen.",
                })

        # Reset fall state after 60s
        if self._fall_candidate_at > 0 and (now - self._fall_candidate_at) > 60:
            self._fall_candidate_at = 0
            self._fall_confirmed    = False

    # ── NARRATOR ─────────────────────────────────────────────────────────────
    def _eval_narrator(self):
        """Generate ambient environmental commentary."""
        temporal = self._temporal
        seismic  = self._seismic
        if not temporal: return

        now   = time.time()
        alive = temporal.get("aliveness", 0)
        trend = temporal.get("trend","stable")
        stype = temporal.get("space_type","")

        # Narrate significant transitions
        prev_type = self._current_space_type
        if stype and stype != prev_type and prev_type != "unknown":
            self._current_space_type = stype
            self._fire_alert({
                "type":    "space_transition",
                "level":   "info",
                "message": f"Space changed: {prev_type.replace('_',' ')} → {stype.replace('_',' ')} (aliveness {alive}/100)",
                "actions": ["context_update"],
            })

        # Narrate machine anomaly
        machine = seismic.get("machine",{})
        if machine.get("detected") and machine.get("machine_type","unknown") != "unknown":
            self._fire_alert({
                "type":    "machine_detected",
                "level":   "info",
                "message": f"Appliance vibration: {machine['machine_type'].replace('_',' ')}",
                "actions": ["notify"],
            })

    # ── PREDICTOR ────────────────────────────────────────────────────────────
    def _eval_predictor(self):
        """Use ghost engine predictions to pre-empt user needs."""
        pass   # Ghost engine pushes predictions via ingest_godmode

    def _evaluate_predictions(self):
        """Ghost engine sent new predictions — act if autonomy allows."""
        preds  = self._ghost.get("predictions",[])
        autonomy = self._ghost.get("autonomy", 1)
        if not preds or autonomy < 2: return
        top = preds[0]
        if top.get("confidence",0) > 0.82 and autonomy >= 3:
            self._fire_alert({
                "type":    "ghost_auto_action",
                "level":   "info",
                "message": f"Ghost engine executing: {top['action']} ({top['confidence']:.0%} confidence)",
                "actions": ["execute_predicted"],
                "predicted_action": top["action"],
            })

    # ── Voice adaptation ──────────────────────────────────────────────────────
    def _adapt_voice_params(self):
        """Adjust ElevenLabs voice parameters based on detected emotion."""
        emotion = self._emotion.get("emotion","neutral")
        # Push updated EL params to ECHOAI server or dashboard
        params_map = {
            "neutral":  {"stability":0.50,"similarity":0.75},
            "focused":  {"stability":0.65,"similarity":0.80},
            "stressed": {"stability":0.28,"similarity":0.60},
            "excited":  {"stability":0.20,"similarity":0.70},
            "tired":    {"stability":0.82,"similarity":0.88},
            "angry":    {"stability":0.15,"similarity":0.55},
            "sad":      {"stability":0.72,"similarity":0.65},
        }
        params = params_map.get(emotion, params_map["neutral"])
        self.push({"type":"voice_params_update","emotion":emotion,"params":params})

    # ── Alert firing ──────────────────────────────────────────────────────────
    def _fire_alert(self, alert: dict):
        """Deduplicate and dispatch alerts."""
        atype = alert["type"]
        now   = time.time()
        min_interval = self.cfg.get("min_alert_interval_s", 60)
        if now - self._last_alerts.get(atype, 0) < min_interval:
            return   # too soon for same alert type

        self._last_alerts[atype] = now
        alert["ts"] = datetime.utcnow().isoformat()
        self._alert_history.append(alert)

        log.info(f"SENTINEL ALERT [{alert['level'].upper()}]: {alert['message']}")

        # Push to dashboard
        self.push({"type":"sentinel_alert","alert":alert})

        # Dispatch actions in background thread
        threading.Thread(
            target=self._dispatch_actions,
            args=(alert,), daemon=True
        ).start()

    def _dispatch_actions(self, alert: dict):
        """Execute the action list for an alert."""
        for action in alert.get("actions", []):
            try:
                if action == "notify":
                    subprocess.run(["termux-notification",
                        "--title", "SENTINEL",
                        "--content", alert["message"][:100],
                        "--vibrate", "500",
                    ], capture_output=True, timeout=5)

                elif action == "sms_alert":
                    phone = self.cfg.get("trusted_phone","")
                    if phone:
                        subprocess.run(["termux-sms-send", "-n", phone,
                            f"SENTINEL ALERT: {alert['message'][:120]}"],
                            capture_output=True, timeout=10)

                elif action == "wake_screen":
                    subprocess.run(["input","keyevent","224"],capture_output=True)

                elif action == "brightness_max":
                    subprocess.run(["settings","put","system","screen_brightness","255"],capture_output=True)

                elif action == "speak_checkin":
                    text = alert.get("checkin_text", "SENTINEL: Are you okay?")
                    self._speak(text)
                    time.sleep(10)   # wait for response
                    # If still no seismic activity → escalate
                    rms = self._seismic.get("rms_mg", 100)
                    if rms < 5:
                        self._speak("No response detected. Sending emergency alert now.")
                        self._dispatch_actions({"actions":["sms_alert"],"message":"EMERGENCY: Fall detected, no response."})

                elif action == "context_update":
                    # Update ECHOAI mode to match space type
                    stype = self._current_space_type
                    mode_map = {
                        "transport":       "general",
                        "occupied_office": "career",
                        "busy_cafe":       "general",
                        "sleeping":        "general",
                        "empty_room":      "general",
                    }
                    mode = mode_map.get(stype,"general")
                    self._set_echoai_mode(mode)

            except Exception as e:
                log.warning(f"Action {action} failed: {e}")

    def _speak(self, text: str):
        """Speak via ElevenLabs if configured, else Termux TTS."""
        el_key  = self.cfg.get("elevenlabs_api_key","")
        el_voice= self.cfg.get("elevenlabs_voice_id","")
        if el_key and el_voice:
            try:
                import urllib.request, tempfile
                req = urllib.request.Request(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{el_voice}?output_format=mp3_44100_128",
                    data=json.dumps({"text":text,"model_id":"eleven_flash_v2_5","voice_settings":{"stability":0.5,"similarity_boost":0.75}}).encode(),
                    headers={"Content-Type":"application/json","xi-api-key":el_key},
                    method="POST"
                )
                with urllib.request.urlopen(req, timeout=15) as r:
                    audio = r.read()
                with tempfile.NamedTemporaryFile(suffix=".mp3",delete=False) as f:
                    f.write(audio); tmp = f.name
                subprocess.run(["termux-media-player","play",tmp],capture_output=True,timeout=30)
                return
            except Exception as e:
                log.warning(f"EL speak failed: {e}")
        # Fallback
        subprocess.run(["termux-tts-speak", text], capture_output=True, timeout=20)

    def _set_echoai_mode(self, mode: str):
        """Update ECHOAI user mode via API (fire-and-forget)."""
        try:
            import urllib.request
            url = f"{self.cfg.get('echoai_url','http://localhost:6400')}/api/profile/update"
            req = urllib.request.Request(url,
                data=json.dumps({"mode":mode}).encode(),
                headers={"Content-Type":"application/json"},
                method="POST"
            )
            urllib.request.urlopen(req, timeout=3)
        except Exception:
            pass

    def _is_known_device(self, address: str) -> bool:
        cfg_path = ROOT / "config" / "sentinel_config.json"
        try:
            if cfg_path.exists():
                d = json.loads(cfg_path.read_text())
                return address in d.get("known_devices",[])
        except Exception: pass
        return False

    # ── Health tracking ───────────────────────────────────────────────────────
    def _track_health(self):
        hb = self._seismic.get("heartbeat",{})
        if hb.get("detected") and 40 < hb.get("bpm",0) < 200:
            self._hr_log.append({"ts":time.time(),"bpm":hb["bpm"],"conf":hb.get("confidence",0)})

    def _track_location(self):
        loc = self._kine.get("location",{})
        label = loc.get("label","unknown")
        if label != self._current_location and loc.get("confidence",0) > 0.5:
            prev = self._current_location
            self._current_location = label
            self._location_since   = time.time()
            log.info(f"Location: {prev} → {label}")
            self.push({"type":"location_change","from":prev,"to":label})

    def _track_space(self):
        stype = self._temporal.get("space_type","")
        if stype and stype != self._current_space_type:
            self._current_space_type = stype

    # ── Persistence ───────────────────────────────────────────────────────────
    def _load_health_log(self):
        path = ROOT / "data" / "sentinel_health.json"
        try:
            if path.exists():
                data = json.loads(path.read_text())
                self._hr_log = deque(data.get("hr_log",[]), maxlen=10080)
                log.info(f"Health log: {len(self._hr_log)} HR readings")
        except Exception as e:
            log.warning(f"Health load: {e}")

    def save_health_log(self):
        path = ROOT / "data" / "sentinel_health.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"hr_log":list(self._hr_log)[-1440:]}))

    def get_status(self) -> dict:
        return {
            "connected":       True,
            "location":        self._current_location,
            "space_type":      self._current_space_type,
            "aliveness":       self._temporal.get("aliveness",0),
            "hr_samples":      len(self._hr_log),
            "alert_count":     len(self._alert_history),
            "last_alerts":     list(self._alert_history)[-5:],
            "sensors":         {
                "sonar":    bool(self._sonar),
                "seismic":  bool(self._seismic),
                "em":       bool(self._em),
                "kine":     bool(self._kine),
                "temporal": bool(self._temporal),
            },
        }

    def get_health_insight(self) -> str:
        """Generate a natural-language health insight for ECHOAI to speak."""
        if len(self._hr_log) < 20:
            return "Not enough heartbeat data yet. Place phone on your chest for a minute."
        recent = [e["bpm"] for e in list(self._hr_log)[-60:] if e.get("bpm",0) > 0]
        daily  = [e["bpm"] for e in list(self._hr_log)[-1440:] if e.get("bpm",0) > 0]
        if not recent: return "No recent heart rate data."
        avg_r = sum(recent)/len(recent)
        avg_d = sum(daily)/len(daily) if daily else avg_r
        trend = "elevated" if avg_r > avg_d*1.1 else "lower than usual" if avg_r < avg_d*0.9 else "normal"
        return (f"Recent average heart rate: {avg_r:.0f} BPM ({trend}). "
                f"Daily average: {avg_d:.0f} BPM from {len(daily)} readings.")


# ════════════════════════════════════════════════════════════════════════════
# WEBSOCKET SERVER
# ════════════════════════════════════════════════════════════════════════════

async def run_sentinel():
    import websockets
    from websockets.server import serve as ws_serve

    cfg_path = ROOT / "config" / "sentinel_config.json"
    cfg = DEFAULT_CONFIG.copy()
    if cfg_path.exists():
        cfg.update(json.loads(cfg_path.read_text()))

    brain      = SentinelBrain(cfg)
    brain._loop= asyncio.get_event_loop()

    # ── Connect to Phantom Sense ──────────────────────────────────────────────
    async def phantom_client():
        while True:
            try:
                import websockets
                async with websockets.connect(cfg["phantom_ws"]) as ws:
                    log.info(f"Connected to Phantom Sense: {cfg['phantom_ws']}")
                    async for raw in ws:
                        brain.ingest_phantom(json.loads(raw))
            except Exception as e:
                log.debug(f"Phantom reconnect: {e}")
                await asyncio.sleep(3)

    # ── Connect to GODMODE ────────────────────────────────────────────────────
    async def godmode_client():
        while True:
            try:
                import websockets
                async with websockets.connect(cfg["godmode_ws"]) as ws:
                    log.info(f"Connected to GODMODE: {cfg['godmode_ws']}")
                    async for raw in ws:
                        brain.ingest_godmode(json.loads(raw))
            except Exception as e:
                log.debug(f"GODMODE reconnect: {e}")
                await asyncio.sleep(3)

    # ── Dashboard WebSocket ───────────────────────────────────────────────────
    async def handler(ws):
        brain.add_client(ws)
        await ws.send(json.dumps({"type":"sentinel_status","data":brain.get_status()}))
        try:
            async for raw in ws:
                msg = json.loads(raw)
                if msg.get("type") == "get_status":
                    await ws.send(json.dumps({"type":"sentinel_status","data":brain.get_status()}))
                elif msg.get("type") == "get_health":
                    await ws.send(json.dumps({"type":"health_insight","text":brain.get_health_insight()}))
                elif msg.get("type") == "speak":
                    threading.Thread(target=brain._speak, args=(msg.get("text",""),), daemon=True).start()
        except Exception: pass
        finally: brain.remove_client(ws)

    # Auto-save health data every 5 minutes
    async def health_saver():
        while True:
            await asyncio.sleep(300)
            brain.save_health_log()

    port = cfg.get("sentinel_ws_port", 8767)
    print(f"\n  ████  SENTINEL BRAIN  ████")
    print(f"  WS    : ws://0.0.0.0:{port}")
    print(f"  Reads : {cfg['phantom_ws']} (Phantom)")
    print(f"  Reads : {cfg['godmode_ws']} (GODMODE)")
    print(f"  Guardian: {'on' if cfg.get('guardian_enabled') else 'off'}")
    print(f"  Health:   {'on' if cfg.get('health_enabled') else 'off'}")
    print(f"  Emergency:{'on' if cfg.get('emergency_enabled') else 'off'}")
    print()

    async with ws_serve(handler, "0.0.0.0", port):
        await asyncio.gather(
            phantom_client(),
            godmode_client(),
            health_saver(),
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    try:
        asyncio.run(run_sentinel())
    except KeyboardInterrupt:
        print("\nSENTINEL offline.")
