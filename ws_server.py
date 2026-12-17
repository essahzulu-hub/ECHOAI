#!/usr/bin/env python3
"""
ECHOCTL WebSocket + REST Bridge Server
Connects the Python voice pipeline to the Next.js frontend.
Runs on port 8765 (WebSocket) and 8766 (REST/status).

Msg protocol (client → server):
  {"type":"command", "text":"open whatsapp"}
  {"type":"robot",   "direction":"F"}
  {"type":"get_status"}
  {"type":"ping"}
  {"type":"get_voices"}

Msg protocol (server → client):
  {"type":"result",  "success":true, "feedback":"...", "action":"...", "params":{}}
  {"type":"status",  "battery":74, "wifi":true, "bluetooth":false, "cpu":12.3, "uptime":360}
  {"type":"log",     "level":"info", "message":"..."}
  {"type":"voices",  "voices":[...]}
  {"type":"pong"}
"""

import os, sys, json, asyncio, logging, time, threading
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "core"))

try:
    import websockets
    from websockets.server import serve as ws_serve
except ImportError:
    print("websockets not installed. Run: pip install websockets")
    sys.exit(1)

log = logging.getLogger("WSServer")

# ── Lazy imports for pipeline ──────────────────────────────────────────────────
_pipeline_loaded = False
_intent_engine   = None
_executor        = None
_security        = None
_memory          = None
_learner         = None
_cfg             = None

def _load_pipeline():
    global _pipeline_loaded, _intent_engine, _executor, _security, _memory, _learner, _cfg
    if _pipeline_loaded:
        return
    try:
        import json as _json
        cfg_path = ROOT / "config" / "settings.json"
        _cfg = _json.loads(cfg_path.read_text())
        for key in ("vosk_model",):
            if key in _cfg:
                _cfg[key] = str(Path(_cfg[key]).expanduser())

        from intent_engine   import IntentEngine
        from command_executor import CommandExecutor
        from security        import SecurityManager, ContextMemory, AdaptiveLearner

        _intent_engine = IntentEngine(_cfg, ROOT)
        _executor      = CommandExecutor(_cfg, ROOT)
        _security      = SecurityManager(_cfg)
        _memory        = ContextMemory(_cfg)
        _learner       = AdaptiveLearner(_cfg, ROOT)
        _pipeline_loaded = True
        log.info("Pipeline loaded")
    except Exception as e:
        log.error(f"Pipeline load failed: {e}")

# ── Connected clients set ──────────────────────────────────────────────────────
_clients: set = set()
_log_buffer: list = []   # last 200 log lines for late-joiners

def _add_log(level: str, message: str):
    entry = {"type":"log","level":level,"message":message,
             "ts": datetime.utcnow().isoformat()}
    _log_buffer.append(entry)
    if len(_log_buffer) > 200:
        _log_buffer.pop(0)
    asyncio.run_coroutine_threadsafe(
        _broadcast(json.dumps(entry)),
        _loop
    )

_loop: asyncio.AbstractEventLoop = None

async def _broadcast(msg: str):
    if not _clients:
        return
    dead = set()
    for ws in set(_clients):
        try:
            await ws.send(msg)
        except Exception:
            dead.add(ws)
    _clients.difference_update(dead)

# ── Status polling ─────────────────────────────────────────────────────────────
async def _status_broadcaster():
    """Push system status to all clients every 10 seconds."""
    import subprocess
    while True:
        await asyncio.sleep(10)
        if not _clients:
            continue
        try:
            status = await asyncio.get_event_loop().run_in_executor(None, _collect_status)
            await _broadcast(json.dumps(status))
        except Exception as e:
            log.debug(f"Status broadcast error: {e}")

def _collect_status() -> dict:
    import subprocess, json as _json
    status = {"type": "status"}

    # Battery via Termux:API
    try:
        r = subprocess.run(["termux-battery-status"],
                           capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            d = _json.loads(r.stdout)
            status["battery"]   = d.get("percentage", 0)
            status["charging"]  = d.get("status", "") in ("CHARGING","FULL")
            status["plugged"]   = d.get("plugged", "")
    except Exception:
        status["battery"] = -1

    # WiFi
    try:
        r = subprocess.run(["termux-wifi-connectioninfo"],
                           capture_output=True, text=True, timeout=4)
        if r.returncode == 0:
            d = _json.loads(r.stdout)
            status["wifi"]     = bool(d.get("ssid"))
            status["wifi_ssid"]= d.get("ssid","")
            status["wifi_rssi"]= d.get("rssi", 0)
    except Exception:
        status["wifi"] = False

    # CPU / RAM
    try:
        import psutil
        status["cpu"]  = psutil.cpu_percent(interval=0.3)
        vm = psutil.virtual_memory()
        status["ram_used"]  = vm.used  // 1_000_000
        status["ram_total"] = vm.total // 1_000_000
        status["ram_pct"]   = vm.percent
    except Exception:
        status["cpu"] = 0

    status["uptime"] = int(time.time())
    return status

# ── Command handler ────────────────────────────────────────────────────────────
async def _handle_command(ws, text: str) -> dict:
    _load_pipeline()
    if not _pipeline_loaded:
        return {"type":"result","success":False,
                "feedback":"Pipeline not loaded","action":"error"}

    loop = asyncio.get_event_loop()

    # Run synchronous intent + execute in thread pool
    def process():
        intent = _intent_engine.classify(text, _memory.get_context())
        log.info(f"Intent: {intent['action']!r} ({intent['confidence']:.2f})")
        _add_log("info", f"Intent: {intent['action']!r} conf={intent['confidence']:.2f}")

        if intent["action"] == "unknown" or intent["confidence"] < 0.35:
            custom = _learner.lookup(text)
            if custom:
                intent = custom

        result = _executor.execute(intent)
        _memory.push(text, intent["action"], result)
        return intent, result

    intent, result = await loop.run_in_executor(None, process)

    return {
        "type":      "result",
        "success":   result.get("success", False),
        "feedback":  result.get("feedback", ""),
        "action":    intent.get("action", "unknown"),
        "confidence":round(intent.get("confidence", 0), 3),
        "dangerous": intent.get("dangerous", False),
        "params":    intent.get("params", {}),
        "error":     result.get("error", ""),
    }

async def _get_voices() -> dict:
    """Return ElevenLabs voices from the Python side config."""
    try:
        cfg_path = ROOT / "config" / "settings.json"
        cfg = json.loads(cfg_path.read_text())
        el_key = cfg.get("elevenlabs_api_key") or os.environ.get("ELEVENLABS_API_KEY","")
        if not el_key:
            return {"type":"voices","voices":[],"error":"No ElevenLabs API key"}

        import urllib.request, urllib.error
        req = urllib.request.Request(
            "https://api.elevenlabs.io/v1/voices",
            headers={"xi-api-key": el_key, "Content-Type":"application/json"}
        )
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read())
            voices = [
                {"id": v["voice_id"], "name": v["name"],
                 "category": v.get("category","premade"),
                 "preview_url": v.get("preview_url","")}
                for v in data.get("voices", [])
            ]
            return {"type":"voices","voices":voices}
    except Exception as e:
        return {"type":"voices","voices":[],"error":str(e)}

# ── WebSocket handler ──────────────────────────────────────────────────────────
async def handler(ws):
    _clients.add(ws)
    remote = ws.remote_address
    log.info(f"Client connected: {remote}")
    _add_log("info", f"Dashboard connected from {remote}")

    # Send recent log history to new joiner
    for entry in _log_buffer[-50:]:
        try:
            await ws.send(json.dumps(entry))
        except Exception:
            break

    # Send current status immediately
    try:
        status = await asyncio.get_event_loop().run_in_executor(None, _collect_status)
        await ws.send(json.dumps(status))
    except Exception:
        pass

    try:
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue

            mtype = msg.get("type","")

            if mtype == "ping":
                await ws.send(json.dumps({"type":"pong"}))

            elif mtype == "command":
                text = (msg.get("text") or "").strip()
                if text:
                    _add_log("info", f"CMD from dashboard: {text!r}")
                    result = await _handle_command(ws, text)
                    await ws.send(json.dumps(result))

            elif mtype == "robot":
                direction = (msg.get("direction") or "S").upper()[:1]
                _add_log("info", f"Robot: {direction}")
                _load_pipeline()
                if _pipeline_loaded:
                    loop = asyncio.get_event_loop()
                    res = await loop.run_in_executor(
                        None, lambda: _executor._send_robot_raw(direction))
                    await ws.send(json.dumps({
                        "type":"result","success":res.get("success",False),
                        "feedback":res.get("feedback",""),"action":f"robot_{direction}"
                    }))

            elif mtype == "get_status":
                status = await asyncio.get_event_loop().run_in_executor(None, _collect_status)
                await ws.send(json.dumps(status))

            elif mtype == "get_voices":
                voices = await _get_voices()
                await ws.send(json.dumps(voices))

            elif mtype == "get_logs":
                count = min(int(msg.get("count", 50)), 200)
                for entry in _log_buffer[-count:]:
                    await ws.send(json.dumps(entry))

    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        _clients.discard(ws)
        log.info(f"Client disconnected: {remote}")

# ── Main ───────────────────────────────────────────────────────────────────────
async def main(host="0.0.0.0", port=8765):
    global _loop
    _loop = asyncio.get_event_loop()

    # Pre-load pipeline
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _load_pipeline)

    # Start status broadcaster
    asyncio.create_task(_status_broadcaster())

    log.info(f"WebSocket server starting on ws://{host}:{port}")
    print(f"\n  ● ECHOCTL WebSocket: ws://{host}:{port}")
    print(f"  ● Dashboard:         http://localhost:3000\n")

    async with ws_serve(handler, host, port,
                        ping_interval=20, ping_timeout=10,
                        max_size=4 * 1024 * 1024):
        await asyncio.Future()   # run forever

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nWebSocket server stopped.")
