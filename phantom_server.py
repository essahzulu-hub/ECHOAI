#!/usr/bin/env python3
"""
PHANTOM SENSE — WebSocket Server
Orchestrates all 5 new senses and pushes real-time data to Next.js.
"""

import asyncio, json, logging, time, threading
from pathlib import Path
import sys

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "core"))

try:
    import websockets
    from websockets.server import serve as ws_serve
except ImportError:
    print("pip install websockets"); sys.exit(1)

from sonar      import SonarEngine
from seismic    import SeismicEngine
from em_vision  import EMVisionEngine
from kinesthetic import KinestheticMemory, TemporalTextureEngine

log = logging.getLogger("PhantomSense")

_clients: set = set()
_loop: asyncio.AbstractEventLoop = None

# ── Engine instances ──────────────────────────────────────────────────────────
_sonar:    SonarEngine          = None
_seismic:  SeismicEngine        = None
_em:       EMVisionEngine       = None
_kine:     KinestheticMemory    = None
_temporal: TemporalTextureEngine= None
_cfg:      dict                 = {}


async def _broadcast(msg: dict):
    if not _clients: return
    raw  = json.dumps(msg)
    dead = set()
    for ws in set(_clients):
        try:   await ws.send(raw)
        except: dead.add(ws)
    _clients.difference_update(dead)


def push(msg: dict):
    if _loop and not _loop.is_closed():
        asyncio.run_coroutine_threadsafe(_broadcast(msg), _loop)


# ── Engine callbacks ──────────────────────────────────────────────────────────

def on_sonar(data: dict):
    push({"type": "sonar", "data": data})
    # Feed temporal texture
    if _temporal:
        _temporal.ingest(
            _seismic.get_latest() if _seismic else {},
            _em.get_latest()      if _em      else {},
            data,
        )


def on_seismic(data: dict):
    push({"type": "seismic", "data": data})


def on_em(data: dict):
    push({"type": "em_vision", "data": data})


def on_kinesthetic(data: dict):
    push({"type": "kinesthetic", "data": data})


def on_temporal(data: dict):
    push({"type": "temporal", "data": data})


# ── Init ──────────────────────────────────────────────────────────────────────

def init_engines():
    global _sonar, _seismic, _em, _kine, _temporal, _cfg

    cfg_path = ROOT / "config" / "phantom_config.json"
    if cfg_path.exists():
        _cfg = json.loads(cfg_path.read_text())
    else:
        _cfg = {
            "sonar_interval_s": 1.5,
            "data_dir": str(ROOT / "data"),
        }

    _sonar    = SonarEngine(_cfg)
    _seismic  = SeismicEngine(_cfg)
    _em       = EMVisionEngine(_cfg)
    _kine     = KinestheticMemory(_cfg)
    _temporal = TemporalTextureEngine(_cfg)

    # Temporal texture also fed from seismic
    _seismic.subscribe(on_seismic)
    _em.subscribe(on_em)
    _sonar.subscribe(on_sonar)
    _kine.subscribe(on_kinesthetic)
    _temporal.subscribe(on_temporal)

    # Start all engines
    _sonar.start()
    _seismic.start()
    _em.start()
    _kine.start()

    log.info("All PHANTOM SENSE engines running")


# ── WebSocket handler ─────────────────────────────────────────────────────────

async def handler(ws):
    _clients.add(ws)
    log.info(f"Client connected: {ws.remote_address}")

    # ── Send current state on connect ────────────────────────────────────────
    # ALL inside try/except so a single engine failure cannot close the socket.
    try:
        for engine, etype in [(_sonar,"sonar"),(_seismic,"seismic"),
                               (_em,"em_vision"),(_kine,"kinesthetic"),
                               (_temporal,"temporal")]:
            if engine:
                try:
                    d = engine.get_latest()
                    if d:
                        await ws.send(json.dumps(d if False else {"type": etype, "data": d}))
                except Exception as e:
                    log.warning(f"Initial send [{etype}] failed: {e}")

        if _kine:
            try:
                await ws.send(json.dumps({
                    "type": "kine_locations",
                    "locations": _kine.list_locations(),
                }))
            except Exception as e:
                log.warning(f"Initial send [kine_locations] failed: {e}")

        if _em:
            try:
                loc = _em.recognize_location()
                # Sanitise any non-JSON-safe floats before sending
                loc = {k: (0 if isinstance(v, float) and (v != v or abs(v) == float('inf')) else v)
                       for k, v in loc.items()}
                await ws.send(json.dumps({"type": "em_location", "data": loc}))
            except Exception as e:
                log.warning(f"Initial send [em_location] failed: {e}")

    except Exception as e:
        log.error(f"Handler init error (connection will stay open): {e}")

    # ── Message loop ──────────────────────────────────────────────────────────
    try:
        async for raw in ws:
            try: msg = json.loads(raw)
            except: continue

            mtype = msg.get("type","")

            if mtype == "sonar_ping":
                loop = asyncio.get_event_loop()
                r = await loop.run_in_executor(None, _sonar.measure_once)
                await ws.send(json.dumps({"type": "sonar_result", "data": r}))

            elif mtype == "kine_learn_start":
                label = msg.get("label","unlabeled")
                if _kine: r = _kine.start_learning(label)
                await ws.send(json.dumps({"type": "kine_learning", **r}))

            elif mtype == "kine_learn_stop":
                if _kine:
                    r = _kine.stop_learning()
                    await ws.send(json.dumps({"type": "kine_learned", **r,
                        "locations": _kine.list_locations()}))

            elif mtype == "kine_forget":
                if _kine:
                    r = _kine.forget_location(msg.get("label",""))
                    await ws.send(json.dumps({"type": "kine_forgotten", **r}))

            elif mtype == "em_learn":
                if _em:
                    r = _em.learn_location(msg.get("label","home"))
                    await ws.send(json.dumps({"type": "em_learned", **r}))

            elif mtype == "get_all":
                for engine, etype in [(_sonar,"sonar"),(_seismic,"seismic"),
                                       (_em,"em_vision"),(_kine,"kinesthetic"),
                                       (_temporal,"temporal")]:
                    if engine:
                        d = engine.get_latest()
                        if d: await ws.send(json.dumps({"type": etype, "data": d}))

            elif mtype == "ping":
                await ws.send(json.dumps({"type":"pong","ts":time.time()}))

    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        _clients.discard(ws)


async def main():
    global _loop
    _loop = asyncio.get_event_loop()
    loop  = asyncio.get_event_loop()
    await loop.run_in_executor(None, init_engines)

    port = int(_cfg.get("ws_port", 8766))

    print(f"\n  ████  PHANTOM SENSE  ████")
    print(f"  WebSocket   : ws://0.0.0.0:{port}")
    print(f"  Dashboard   : http://localhost:3001")
    print(f"  Senses      : Sonar · Seismic · EM Vision · Kinesthetic · Temporal")
    print()

    async with ws_serve(handler, "0.0.0.0", port, ping_interval=20):
        await asyncio.Future()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nPhantom Sense offline.")
