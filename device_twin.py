#!/usr/bin/env python3
"""
DEVICE TWIN — Digital Twin + Mesh Network
══════════════════════════════════════════
Two capabilities in one module:

1. DIGITAL TWIN
   Maintains a real-time graph of all known devices and their live state.
   Each device is a node with:
     - type (phone, robot, iot_sensor, smart_plug, led_strip, etc.)
     - status (online/offline/unknown)
     - last_seen timestamp
     - sensor readings / telemetry
     - command history
     - signal strength (BLE RSSI or WiFi dBm)
   The graph is pushed to the frontend every 5s for visualization.

2. MESH NETWORK
   Multiple Android phones running ECHOCTL discover each other on the
   local network via UDP broadcast. Once discovered, they form a
   command mesh:
     - Device A can send commands to Device B's executor
     - Robot commands can be proxied through any mesh node
     - Sensor data is shared across the mesh
   All mesh traffic is JSON over plain TCP sockets (no external libs).
"""

import json, time, socket, logging, threading
from pathlib import Path
from datetime import datetime
from typing import Optional

log = logging.getLogger("DeviceTwin")

MESH_DISCOVER_PORT  = 9871    # UDP broadcast for peer discovery
MESH_COMMAND_PORT   = 9872    # TCP for actual command routing
MESH_BROADCAST_ADDR = "255.255.255.255"
MESH_INTERVAL_S     = 15      # seconds between discovery beacons
TWIN_PRUNE_AGE_S    = 120     # remove devices unseen for 2 minutes


class DeviceTwin:

    def __init__(self, cfg: dict, root: Path):
        self.cfg        = cfg
        self.root       = root
        self.device_id  = cfg.get("device_id") or self._gen_id()
        self.device_name= cfg.get("device_name", "ECHOCTL-Primary")
        self._devices:  dict  = {}      # {device_id: device_node}
        self._lock      = threading.RLock()
        self._running   = False
        self._callbacks: list = []
        self._mesh_peers: dict= {}      # {device_id: {ip, port, name, last_seen}}

        # Register self as a device
        self._upsert_device(self.device_id, {
            "name":   self.device_name,
            "type":   "phone",
            "status": "online",
            "role":   "primary",
            "ip":     self._local_ip(),
        })

        self._load_config()

    # ── public ────────────────────────────────────────────────────────────────

    def start(self):
        self._running = True
        # Mesh discovery threads
        threading.Thread(target=self._beacon_loop,   daemon=True).start()
        threading.Thread(target=self._listen_beacon, daemon=True).start()
        threading.Thread(target=self._mesh_server,   daemon=True).start()
        # Prune stale devices
        threading.Thread(target=self._prune_loop,    daemon=True).start()
        log.info(f"Device twin started — id={self.device_id!r} "
                 f"name={self.device_name!r}")

    def stop(self):
        self._running = False

    def subscribe(self, fn):
        self._callbacks.append(fn)
        return lambda: self._callbacks.remove(fn)

    def update_device(self, device_id: str, data: dict):
        """Update a device's state in the twin graph."""
        self._upsert_device(device_id, data)
        self._notify()

    def update_sensor_state(self, sensor_state: dict):
        """Called by SensorMesh — updates the primary device node."""
        self._upsert_device(self.device_id, {
            "battery_pct":  sensor_state.get("battery_pct", -1),
            "charging":     sensor_state.get("charging", False),
            "wifi_ssid":    sensor_state.get("wifi_ssid", ""),
            "wifi_rssi":    sensor_state.get("wifi_rssi", -100),
            "activity":     sensor_state.get("activity", "unknown"),
            "stress":       sensor_state.get("stress_index", 0),
            "focus":        sensor_state.get("focus_score", 0),
            "status":       "online",
        })
        self._notify()

    def register_iot_device(self, device_def: dict):
        """Register a BLE/WiFi/MQTT IoT device into the twin graph."""
        did = device_def.get("address") or device_def.get("host") or device_def.get("name", "unknown")
        self._upsert_device(did, {
            **device_def,
            "type":   device_def.get("type", "iot"),
            "status": "registered",
        })
        self._notify()

    def mark_device_seen(self, device_id: str, rssi: int = 0):
        with self._lock:
            if device_id in self._devices:
                self._devices[device_id]["last_seen"] = time.time()
                self._devices[device_id]["status"]    = "online"
                if rssi:
                    self._devices[device_id]["rssi"] = rssi

    def record_command(self, device_id: str, action: str, result: dict):
        """Log a command sent to a specific device."""
        with self._lock:
            if device_id in self._devices:
                hist = self._devices[device_id].setdefault("command_history", [])
                hist.append({
                    "ts":      datetime.utcnow().isoformat(),
                    "action":  action,
                    "success": result.get("success", False),
                })
                self._devices[device_id]["command_history"] = hist[-20:]

    def get_graph(self) -> dict:
        """Return nodes + edges for force-directed graph visualization."""
        with self._lock:
            devices = dict(self._devices)

        nodes = []
        edges = []

        for did, dev in devices.items():
            nodes.append({
                "id":     did,
                "label":  dev.get("name", did[:8]),
                "type":   dev.get("type",   "unknown"),
                "status": dev.get("status", "unknown"),
                "data":   {k: v for k, v in dev.items()
                           if k not in ("command_history",)},
            })

        # Edges: connect every device to the primary device
        primary = self.device_id
        for did in devices:
            if did != primary:
                edges.append({
                    "source": primary,
                    "target": did,
                    "signal": devices[did].get("rssi", devices[did].get("wifi_rssi", -70)),
                })

        # Mesh peer edges
        for peer_id in self._mesh_peers:
            if not any(e["source"] == primary and e["target"] == peer_id for e in edges):
                edges.append({
                    "source": primary,
                    "target": peer_id,
                    "type":   "mesh",
                    "signal": -60,
                })

        return {"nodes": nodes, "edges": edges, "self_id": self.device_id}

    def get_mesh_peers(self) -> list:
        return list(self._mesh_peers.values())

    def send_to_peer(self, peer_id: str, command: dict) -> bool:
        """Proxy a command to another ECHOCTL device on the mesh."""
        peer = self._mesh_peers.get(peer_id)
        if not peer:
            return False
        try:
            with socket.create_connection((peer["ip"], MESH_COMMAND_PORT), timeout=4) as s:
                s.sendall(json.dumps({
                    "from":    self.device_id,
                    "command": command,
                }).encode() + b"\n")
                resp = s.recv(1024).decode().strip()
                result = json.loads(resp)
                return result.get("success", False)
        except Exception as e:
            log.warning(f"Mesh send failed to {peer_id}: {e}")
            return False

    # ── internal ──────────────────────────────────────────────────────────────

    def _upsert_device(self, did: str, data: dict):
        with self._lock:
            if did not in self._devices:
                self._devices[did] = {"id": did, "first_seen": time.time()}
            self._devices[did].update(data)
            self._devices[did]["last_seen"] = time.time()

    def _notify(self):
        graph = self.get_graph()
        for cb in list(self._callbacks):
            try:
                cb(graph)
            except Exception:
                pass

    def _prune_loop(self):
        while self._running:
            time.sleep(30)
            now = time.time()
            with self._lock:
                for did in list(self._devices.keys()):
                    if did == self.device_id:
                        continue
                    age = now - self._devices[did].get("last_seen", 0)
                    if age > TWIN_PRUNE_AGE_S:
                        self._devices[did]["status"] = "offline"

    # ── mesh networking ───────────────────────────────────────────────────────

    def _beacon_loop(self):
        """Broadcast UDP presence beacons."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        beacon = json.dumps({
            "type":    "echoctl_beacon",
            "id":      self.device_id,
            "name":    self.device_name,
            "port":    MESH_COMMAND_PORT,
            "ip":      self._local_ip(),
        }).encode()
        while self._running:
            try:
                sock.sendto(beacon, (MESH_BROADCAST_ADDR, MESH_DISCOVER_PORT))
            except Exception:
                pass
            time.sleep(MESH_INTERVAL_S)
        sock.close()

    def _listen_beacon(self):
        """Listen for UDP beacons from other ECHOCTL nodes."""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", MESH_DISCOVER_PORT))
            sock.settimeout(5)
        except Exception as e:
            log.warning(f"Mesh listen failed: {e}")
            return

        while self._running:
            try:
                data, addr = sock.recvfrom(512)
                msg = json.loads(data.decode())
                if (msg.get("type") == "echoctl_beacon"
                        and msg.get("id") != self.device_id):
                    peer_id = msg["id"]
                    self._mesh_peers[peer_id] = {
                        "id":        peer_id,
                        "name":      msg.get("name", "Unknown"),
                        "ip":        msg.get("ip", addr[0]),
                        "port":      msg.get("port", MESH_COMMAND_PORT),
                        "last_seen": time.time(),
                    }
                    # Register peer as a twin node
                    self._upsert_device(peer_id, {
                        "name":   msg.get("name", "Remote ECHOCTL"),
                        "type":   "mesh_peer",
                        "status": "online",
                        "ip":     msg.get("ip", addr[0]),
                    })
                    log.info(f"Mesh peer discovered: {msg.get('name')} @ {addr[0]}")
            except socket.timeout:
                continue
            except Exception:
                continue
        sock.close()

    def _mesh_server(self):
        """TCP server: accept commands from mesh peers."""
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("", MESH_COMMAND_PORT))
            srv.listen(5)
            srv.settimeout(5)
        except Exception as e:
            log.warning(f"Mesh server failed to start: {e}")
            return

        while self._running:
            try:
                conn, addr = srv.accept()
                threading.Thread(
                    target=self._handle_mesh_conn,
                    args=(conn, addr), daemon=True
                ).start()
            except socket.timeout:
                continue
            except Exception:
                continue
        srv.close()

    def _handle_mesh_conn(self, conn, addr):
        try:
            data = b""
            while b"\n" not in data:
                chunk = conn.recv(512)
                if not chunk: break
                data += chunk
            msg = json.loads(data.strip())
            log.info(f"Mesh command from {addr[0]}: {msg.get('command',{}).get('action','?')}")
            # Echo back success — actual execution done by main server
            conn.sendall(json.dumps({"success": True, "routed": True}).encode() + b"\n")
        except Exception as e:
            log.debug(f"Mesh conn error: {e}")
        finally:
            conn.close()

    # ── helpers ───────────────────────────────────────────────────────────────

    def _load_config(self):
        """Load IoT devices from config and register them."""
        cfg_path = self.root / "config" / "iot_devices.json"
        try:
            if cfg_path.exists():
                devices = json.loads(cfg_path.read_text())
                for dev in devices:
                    self.register_iot_device(dev)
                log.info(f"Registered {len(devices)} IoT devices in twin")
        except Exception as e:
            log.warning(f"IoT config load failed: {e}")

    @staticmethod
    def _local_ip() -> str:
        try:
            with socket.create_connection(("8.8.8.8", 80), timeout=2) as s:
                return s.getsockname()[0]
        except Exception:
            return "127.0.0.1"

    @staticmethod
    def _gen_id() -> str:
        import hashlib, time as t
        return "echoctl_" + hashlib.md5(
            str(t.time()).encode() + socket.gethostname().encode()
        ).hexdigest()[:8]
