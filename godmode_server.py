#!/usr/bin/env python3
"""
ECHOCTL GODMODE — WebSocket Server
All engines wired together:
  SensorMesh → GhostEngine + TriggerMatrix + DeviceTwin
  EmotionEngine → ElevenLabs params + TriggerMatrix
  GhostEngine predictions → frontend + optional auto-execution
"""

import os, sys, json, asyncio, logging, time, threading
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

try:
    import websockets
    from websockets.server import serve as ws_serve
except ImportError:
    print("pip install websockets"); sys.exit(1)

# ── Engines ───────────────────────────────────────────────────────────────────
from ghost_engine   import GhostEngine
from sensor_mesh    import SensorMesh
from trigger_matrix import TriggerMatrix, BUILTIN_TRIGGERS
from emotion_engine import EmotionEngine
from device_twin    import DeviceTwin

log = logging.getLogger("GodmodeWS")

_cfg:     dict = {}
_clients: set  = set()
_loop:    asyncio.AbstractEventLoop = None

# Engine instances
_ghost:   GhostEngine   = None
_sensor:  SensorMesh    = None
_triggers:TriggerMatrix = None
_emotion: EmotionEngine = None
_twin:    DeviceTwin    = None
_executor_fn = None
_speak_fn    = None

# ── broadcast helpers ─────────────────────────────────────────────────────────

async def _broadcast(msg: dict):
    if not _clients: return
    raw  = json.dumps(msg)
    dead = set()
    for ws in set(_clients):
        try:
            await ws.send(raw)
        except Exception:
            dead.add(ws)
    _clients.difference_update(dead)

def push(msg: dict):
    """Thread-safe push from engine threads."""
    if _loop and not _loop.is_closed():
        asyncio.run_coroutine_threadsafe(_broadcast(msg), _loop)

# ── engine callbacks ──────────────────────────────────────────────────────────

def on_sensor_update(state: dict):
    push({"type": "sensor_update", "data": state})
    if _ghost:
        ctx = _sensor.get_context_for_ghost()
        preds = _ghost.predict(ctx)
        if preds:
            push({"type": "ghost_predictions", "predictions": preds,
                  "autonomy": _ghost.autonomy})
    if _triggers:
        recent = _ghost.get_recent_timeline(30) if _ghost else []
        _triggers.update_context(state, _emotion.get_state() if _emotion else {},
                                  recent)
    if _twin:
        _twin.update_sensor_state(state)
        graph = _twin.get_graph()
        push({"type": "twin_update", "graph": graph})

def on_emotion_update(state: dict):
    push({"type": "emotion_update", "data": state})

def on_twin_update(graph: dict):
    push({"type": "twin_update", "graph": graph})

# ── initialise all engines ────────────────────────────────────────────────────

def init_engines():
    global _ghost, _sensor, _triggers, _emotion, _twin, _executor_fn, _speak_fn

    cfg_path = ROOT / "config" / "settings.json"
    if not cfg_path.exists():
        cfg_path = ROOT / "settings.json"
    global _cfg
    _cfg = json.loads(cfg_path.read_text())
    for k in ("vosk_model",):
        if k in _cfg:
            _cfg[k] = str(Path(_cfg[k]).expanduser())

    # Lazy-import heavy modules
    try:
        from voice_io         import VoiceIO
        from intent_engine    import IntentEngine
        from command_executor import CommandExecutor

        vio      = VoiceIO(_cfg)
        intent   = IntentEngine(_cfg, ROOT)
        executor = CommandExecutor(_cfg, ROOT)

        _speak_fn    = vio.speak
        _executor_fn = executor.execute
    except Exception as e:
        log.error(f"Pipeline import failed: {e}")
        _speak_fn    = lambda t: log.info(f"[SPEAK] {t}")
        _executor_fn = lambda i: {"success": True, "feedback": f"[mock] {i.get('action')}"}

    # Initialise engines
    _ghost    = GhostEngine(_cfg, ROOT)
    _sensor   = SensorMesh(_cfg)
    _emotion  = EmotionEngine(_cfg)
    _twin     = DeviceTwin(_cfg, ROOT)
    _triggers = TriggerMatrix(_cfg, ROOT, _executor_fn, _speak_fn)

    # Seed built-in triggers if none exist
    if not _triggers.get_triggers():
        for t in BUILTIN_TRIGGERS:
            _triggers.add_trigger(dict(t))

    # Subscribe sensor mesh callbacks
    _sensor.subscribe(on_sensor_update)
    _emotion.subscribe(on_emotion_update)
    _twin.subscribe(on_twin_update)

    # Start all background threads
    _sensor.start()
    _triggers.start()
    _twin.start()

    log.info("All GODMODE engines initialised")


# ── WebSocket handler ─────────────────────────────────────────────────────────

async def handler(ws):
    _clients.add(ws)
    log.info(f"Client connected: {ws.remote_address}")

    # Send current state immediately
    if _sensor:
        await ws.send(json.dumps({"type": "sensor_update", "data": _sensor.get_state()}))
    if _ghost:
        await ws.send(json.dumps({"type": "ghost_stats",
                                   "stats": _ghost.get_stats(),
                                   "insights": _ghost.get_insights()}))
    if _twin:
        await ws.send(json.dumps({"type": "twin_update", "graph": _twin.get_graph()}))
    if _triggers:
        await ws.send(json.dumps({"type": "triggers_list",
                                   "triggers": _triggers.get_triggers()}))

    try:
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except Exception:
                continue

            mtype = msg.get("type", "")

            # ── COMMAND ──────────────────────────────────────────────────────
            if mtype == "command":
                text = (msg.get("text") or "").strip()
                if text and _executor_fn:
                    loop = asyncio.get_event_loop()

                    def process():
                        from intent_engine import IntentEngine
                        intent = IntentEngine(_cfg, ROOT).classify(
                            text, []
                        )
                        result = _executor_fn(intent)
                        # Observe in ghost engine
                        if _ghost:
                            ctx = _sensor.get_context_for_ghost() if _sensor else {}
                            _ghost.observe(intent["action"], intent.get("params",{}), ctx)
                        return intent, result

                    intent, result = await loop.run_in_executor(None, process)
                    await ws.send(json.dumps({
                        "type":      "result",
                        "success":   result.get("success", False),
                        "feedback":  result.get("feedback", ""),
                        "action":    intent.get("action", ""),
                        "confidence":round(intent.get("confidence", 0), 3),
                    }))

            # ── ROBOT ────────────────────────────────────────────────────────
            elif mtype == "robot":
                direction = (msg.get("direction") or "S").upper()[:1]
                if _executor_fn:
                    loop = asyncio.get_event_loop()
                    res  = await loop.run_in_executor(
                        None,
                        lambda: _executor_fn({"action": f"robot_{direction.lower()}",
                                              "params": {}, "dangerous": False,
                                              "confidence": 1.0, "raw": direction})
                    )
                    await ws.send(json.dumps({
                        "type": "result", "success": res.get("success", False),
                        "feedback": res.get("feedback", ""), "action": f"robot_{direction}",
                    }))

            # ── GHOST ────────────────────────────────────────────────────────
            elif mtype == "set_autonomy":
                level = int(msg.get("level", 1))
                if _ghost:
                    _ghost.set_autonomy(level)
                    await ws.send(json.dumps({"type": "autonomy_set", "level": level}))

            elif mtype == "ghost_correct":
                if _ghost:
                    _ghost.correct(msg.get("predicted",""), msg.get("actual",""))
                    await ws.send(json.dumps({"type": "correction_ack"}))

            elif mtype == "get_ghost_stats":
                if _ghost:
                    await ws.send(json.dumps({
                        "type": "ghost_stats",
                        "stats": _ghost.get_stats(),
                        "insights": _ghost.get_insights(),
                    }))

            elif mtype == "get_timeline":
                if _ghost:
                    await ws.send(json.dumps({
                        "type": "timeline",
                        "events": _ghost.get_recent_timeline(int(msg.get("n", 50))),
                    }))

            # ── TRIGGERS ─────────────────────────────────────────────────────
            elif mtype == "add_trigger":
                if _triggers:
                    tid = _triggers.add_trigger(msg.get("trigger", {}))
                    await ws.send(json.dumps({"type": "trigger_added", "id": tid,
                                              "triggers": _triggers.get_triggers()}))

            elif mtype == "remove_trigger":
                if _triggers:
                    _triggers.remove_trigger(msg.get("id", ""))
                    await ws.send(json.dumps({"type": "triggers_list",
                                              "triggers": _triggers.get_triggers()}))

            elif mtype == "toggle_trigger":
                if _triggers:
                    enabled = _triggers.toggle_trigger(msg.get("id", ""))
                    await ws.send(json.dumps({"type": "trigger_toggled",
                                              "id": msg.get("id"), "enabled": enabled,
                                              "triggers": _triggers.get_triggers()}))

            elif mtype == "get_triggers":
                if _triggers:
                    await ws.send(json.dumps({"type": "triggers_list",
                                              "triggers": _triggers.get_triggers()}))

            # ── TWIN ─────────────────────────────────────────────────────────
            elif mtype == "get_twin":
                if _twin:
                    await ws.send(json.dumps({"type": "twin_update",
                                              "graph": _twin.get_graph()}))

            elif mtype == "mesh_send":
                if _twin:
                    ok = _twin.send_to_peer(msg.get("peer_id",""), msg.get("command",{}))
                    await ws.send(json.dumps({"type": "mesh_result", "success": ok}))

            elif mtype == "get_status":
                sensor = _sensor.get_state() if _sensor else {}
                await ws.send(json.dumps({"type": "status", **sensor}))

            elif mtype == "ping":
                await ws.send(json.dumps({"type": "pong"}))

    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        _clients.discard(ws)
        log.info(f"Client disconnected: {ws.remote_address}")


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    global _loop
    _loop = asyncio.get_event_loop()

    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, init_engines)

    host = _cfg.get("ws_host", "0.0.0.0")
    port = int(_cfg.get("ws_port", 8765))

    print(f"\n  ████  ECHOCTL GODMODE  ████")
    print(f"  WebSocket : ws://{host}:{port}")
    print(f"  Dashboard : http://localhost:3000")
    print(f"  Ghost     : autonomy={_ghost.autonomy if _ghost else '?'}")
    print(f"  Sensors   : active")
    print(f"  Twin      : {len(_twin._devices) if _twin else 0} devices\n")

    async with ws_serve(handler, host, port, ping_interval=20, ping_timeout=10):
        await asyncio.Future()

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nGODMODE offline.")
