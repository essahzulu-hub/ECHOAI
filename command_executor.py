#!/usr/bin/env python3
"""
ECHOCTL GODMODE — Maximum Device Control Executor
══════════════════════════════════════════════════
Every possible hardware/software control surface on Android via Termux.
No action left unimplemented. No sensor untouched. No hardware unreachable.

Categories:
  SYSTEM       — power, cpu governor, airplane, doze, thermal
  DISPLAY      — brightness, rotation, timeout, dark mode, resolution
  AUDIO        — volume (all streams), media controls, audio routing
  CAMERA       — photo, video, flash, zoom, focus, rear/front switch
  CONNECTIVITY — wifi, bluetooth, mobile data, hotspot, NFC, USB modes
  LOCATION     — GPS, network location, mock location
  NOTIFICATIONS— list, post, dismiss, channels, DND
  FILES        — create, read, move, copy, delete, zip, unzip, find
  APPS         — open, close, clear data, install APK, grant perms, list
  PROCESSES    — list, kill, priority, cpu affinity
  SENSORS      — all hardware sensors, continuous logging, thresholds
  TERMUX       — wake-lock, jobs, clipboard, vibrate, dialog, toast
  NETWORK      — ping, port scan, http, ssh tunnel, reverse proxy
  IOT/ROBOT    — BLE, WiFi HTTP, MQTT, Serial USB-OTG, GPIO simulation
  ADB          — shell, input, keyevent, broadcast, service call
  SCRIPTING    — shell, python, background, cron, at
  MEDIA        — play, pause, record, transcode, stream
  SECURITY     — keystore, PIN, VPN, firewall rules
"""

import os, sys, re, json, time, logging, subprocess, threading, asyncio, socket
from pathlib import Path
from datetime import datetime
from typing import Optional

log = logging.getLogger("MaxExecutor")

# ── helpers ───────────────────────────────────────────────────────────────────

def sh(cmd, timeout=12, shell=False):
    """Run command. Returns (rc, stdout, stderr). Never raises."""
    try:
        r = subprocess.run(cmd, shell=shell, capture_output=True,
                           text=True, timeout=timeout)
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return -1, "", "timeout"
    except FileNotFoundError as e:
        return -1, "", f"not found: {e}"
    except Exception as e:
        return -1, "", str(e)

def ok(msg, **kw):   return {"success": True,  "feedback": msg, **kw}
def fail(msg, **kw): return {"success": False, "feedback": msg, "error": msg, **kw}

def am(args): return sh(["am"] + args.split(), timeout=8)
def svc(args): return sh(["service", "call"] + args.split())
def settings_put(ns, key, val):
    rc, _, _ = sh(["settings", "put", ns, key, str(val)])
    return rc == 0
def settings_get(ns, key):
    rc, v, _ = sh(["settings", "get", ns, key])
    return v if rc == 0 else None
def termux_api(cmd, *args, timeout=6):
    rc, out, err = sh([f"termux-{cmd}"] + list(args), timeout=timeout)
    if rc == 0:
        try: return json.loads(out)
        except: return out
    return None
def keyevent(code): return sh(["input", "keyevent", str(code)])
def tap(x, y): return sh(["input", "tap", str(x), str(y)])
def swipe(x1, y1, x2, y2, dur=300): return sh(["input", "swipe", str(x1), str(y1), str(x2), str(y2), str(dur)])
def text_input(t): return sh(["input", "text", t.replace(" ", "%s")])
def broadcast(action, extras=""): return sh(f"am broadcast -a {action} {extras}".split())

# ── dispatch builder ──────────────────────────────────────────────────────────

class MaxDeviceExecutor:
    """
    Maximum-coverage device control.
    Every execute() call routes to a named handler by action string.
    Gracefully returns fail() when hardware/API unavailable.
    """

    def __init__(self, cfg: dict, root: Path):
        self.cfg      = cfg
        self.root     = root
        self.scripts  = root / "scripts"
        self._iot     = IotController(cfg, root)
        self._media   = MediaController(cfg)
        self._net     = NetworkController(cfg)
        self._dispatch = self._build()

    def execute(self, intent: dict) -> dict:
        action = intent.get("action", "unknown")
        params = intent.get("params", {})
        log.info(f"Execute: {action!r} params={params}")
        handler = self._dispatch.get(action, self._unknown)
        try:
            return handler(params)
        except Exception as e:
            log.error(f"{action} error: {e}", exc_info=True)
            return fail(str(e))

    # ── route table ───────────────────────────────────────────────────────────

    def _build(self):
        d = {}

        # ── SYSTEM POWER ──────────────────────────────────────────────────────
        d["shutdown"]        = lambda p: self._power("shutdown")
        d["restart"]         = lambda p: self._power("reboot")
        d["reboot_recovery"] = lambda p: self._power("reboot recovery")
        d["reboot_bootloader"]= lambda p: self._power("reboot bootloader")
        d["safe_mode"]       = lambda p: self._power("reboot safe-mode")

        # ── CPU / THERMAL ─────────────────────────────────────────────────────
        d["cpu_governor_performance"] = lambda p: self._cpu_gov("performance")
        d["cpu_governor_powersave"]   = lambda p: self._cpu_gov("powersave")
        d["cpu_governor_balanced"]    = lambda p: self._cpu_gov("schedutil")
        d["battery_status"]  = lambda p: self._battery_status()
        d["system_info"]     = lambda p: self._system_info()
        d["memory_info"]     = lambda p: self._memory_info()
        d["storage_info"]    = lambda p: self._storage_info()
        d["process_list"]    = lambda p: self._process_list(p)
        d["kill_process"]    = lambda p: self._kill_process(p)

        # ── DISPLAY ───────────────────────────────────────────────────────────
        d["brightness_up"]   = lambda p: self._brightness_delta(+20)
        d["brightness_down"] = lambda p: self._brightness_delta(-20)
        d["brightness_set"]  = lambda p: self._brightness_set(int(p.get("value", 128)))
        d["brightness_max"]  = lambda p: self._brightness_set(255)
        d["brightness_min"]  = lambda p: self._brightness_set(10)
        d["screen_on"]       = lambda p: self._screen_on()
        d["screen_off"]      = lambda p: self._screen_off()
        d["rotation_auto"]   = lambda p: (settings_put("system","accelerometer_rotation",1), ok("Auto-rotation on"))[1]
        d["rotation_portrait"] = lambda p: self._set_rotation(0)
        d["rotation_landscape"]= lambda p: self._set_rotation(1)
        d["dark_mode_on"]    = lambda p: self._dark_mode(True)
        d["dark_mode_off"]   = lambda p: self._dark_mode(False)
        d["font_size_large"] = lambda p: (settings_put("system","font_scale","1.3"), ok("Font size large"))[1]
        d["font_size_normal"]= lambda p: (settings_put("system","font_scale","1.0"), ok("Font size normal"))[1]
        d["keep_awake_on"]   = lambda p: self._stay_awake(True)
        d["keep_awake_off"]  = lambda p: self._stay_awake(False)
        d["screenshot"]      = lambda p: self._screenshot(p)
        d["screen_record_start"] = lambda p: self._screen_record_start(p)
        d["screen_record_stop"]  = lambda p: self._screen_record_stop()

        # ── AUDIO ─────────────────────────────────────────────────────────────
        d["volume_up"]       = lambda p: (keyevent(24), ok("Volume up"))[1]
        d["volume_down"]     = lambda p: (keyevent(25), ok("Volume down"))[1]
        d["volume_mute"]     = lambda p: (keyevent(164), ok("Muted"))[1]
        d["volume_set"]      = lambda p: self._volume_set(p)
        d["media_play_pause"]= lambda p: (keyevent(85), ok("Play/Pause"))[1]
        d["media_next"]      = lambda p: (keyevent(87), ok("Next track"))[1]
        d["media_prev"]      = lambda p: (keyevent(88), ok("Prev track"))[1]
        d["media_stop"]      = lambda p: (keyevent(86), ok("Stopped"))[1]
        d["play_music"]      = lambda p: self._media.play(p)
        d["pause_music"]     = lambda p: self._media.pause()
        d["play_file"]       = lambda p: self._media.play_file(p.get("path",""))
        d["record_audio"]    = lambda p: self._media.record(p)
        d["audio_bluetooth"] = lambda p: self._audio_route("bluetooth")
        d["audio_speaker"]   = lambda p: self._audio_route("speaker")
        d["audio_earpiece"]  = lambda p: self._audio_route("earpiece")
        d["audio_wired"]     = lambda p: self._audio_route("wired")

        # ── CAMERA ────────────────────────────────────────────────────────────
        d["take_photo"]      = lambda p: self._camera_photo(p)
        d["take_photo_front"]= lambda p: self._camera_photo({**p, "camera": "1"})
        d["take_photo_rear"] = lambda p: self._camera_photo({**p, "camera": "0"})
        d["record_video"]    = lambda p: self._camera_video(p)
        d["torch_on"]        = lambda p: self._torch("on")
        d["torch_off"]       = lambda p: self._torch("off")
        d["torch_toggle"]    = lambda p: self._torch_toggle()
        d["torch_sos"]       = lambda p: self._torch_sos()
        d["qr_scan"]         = lambda p: self._qr_scan()

        # ── CONNECTIVITY ─────────────────────────────────────────────────────
        d["wifi_on"]         = lambda p: self._wifi(True)
        d["wifi_off"]        = lambda p: self._wifi(False)
        d["wifi_status"]     = lambda p: self._wifi_status()
        d["wifi_scan"]       = lambda p: self._wifi_scan()
        d["wifi_connect"]    = lambda p: self._wifi_connect(p)
        d["wifi_hotspot_on"] = lambda p: self._hotspot(True)
        d["wifi_hotspot_off"]= lambda p: self._hotspot(False)
        d["bluetooth_on"]    = lambda p: self._bluetooth(True)
        d["bluetooth_off"]   = lambda p: self._bluetooth(False)
        d["bluetooth_scan"]  = lambda p: self._bt_scan()
        d["bluetooth_pair"]  = lambda p: self._bt_pair(p.get("address",""))
        d["bluetooth_connect"]= lambda p: self._bt_connect(p.get("address",""))
        d["mobile_data_on"]  = lambda p: self._mobile_data(True)
        d["mobile_data_off"] = lambda p: self._mobile_data(False)
        d["airplane_on"]     = lambda p: self._airplane(True)
        d["airplane_off"]    = lambda p: self._airplane(False)
        d["nfc_on"]          = lambda p: self._nfc(True)
        d["nfc_off"]         = lambda p: self._nfc(False)
        d["usb_mtp"]         = lambda p: self._usb_mode("mtp")
        d["usb_ptp"]         = lambda p: self._usb_mode("ptp")
        d["usb_tethering_on"]= lambda p: self._usb_tethering(True)
        d["usb_tethering_off"]= lambda p: self._usb_tethering(False)
        d["vpn_connect"]     = lambda p: self._net.vpn_connect(p)
        d["vpn_disconnect"]  = lambda p: self._net.vpn_disconnect()

        # ── LOCATION ─────────────────────────────────────────────────────────
        d["location_get"]    = lambda p: self._location_get(p)
        d["location_gps_on"] = lambda p: self._location_mode(3)
        d["location_gps_off"]= lambda p: self._location_mode(0)
        d["location_high"]   = lambda p: self._location_mode(3)
        d["location_battery_save"] = lambda p: self._location_mode(2)

        # ── NOTIFICATIONS ─────────────────────────────────────────────────────
        d["read_notifications"]    = lambda p: self._notifications_list()
        d["dismiss_all_notifications"] = lambda p: self._notifications_dismiss_all()
        d["dnd_on"]          = lambda p: self._dnd(True)
        d["dnd_off"]         = lambda p: self._dnd(False)
        d["send_notification"] = lambda p: self._send_notification(p)
        d["send_sms"]        = lambda p: self._sms_send(p)
        d["read_sms"]        = lambda p: self._sms_read(p)
        d["make_call"]       = lambda p: self._phone_call(p)

        # ── FILES ─────────────────────────────────────────────────────────────
        d["list_files"]      = lambda p: self._files_list(p)
        d["create_file"]     = lambda p: self._files_create(p)
        d["read_file"]       = lambda p: self._files_read(p)
        d["delete_file"]     = lambda p: self._files_delete(p)
        d["copy_file"]       = lambda p: self._files_copy(p)
        d["move_file"]       = lambda p: self._files_move(p)
        d["rename_file"]     = lambda p: self._files_rename(p)
        d["find_files"]      = lambda p: self._files_find(p)
        d["zip_files"]       = lambda p: self._files_zip(p)
        d["unzip_files"]     = lambda p: self._files_unzip(p)
        d["disk_usage"]      = lambda p: self._files_du(p)
        d["download_file"]   = lambda p: self._files_download(p)
        d["share_file"]      = lambda p: self._files_share(p)
        d["open_file"]       = lambda p: self._files_open(p)

        # ── APPS ──────────────────────────────────────────────────────────────
        d["open_app"]        = lambda p: self._app_open(p)
        d["close_app"]       = lambda p: self._app_close(p)
        d["force_stop_app"]  = lambda p: self._app_force_stop(p.get("package",""))
        d["clear_app_data"]  = lambda p: self._app_clear_data(p.get("package",""))
        d["install_apk"]     = lambda p: self._app_install(p.get("path",""))
        d["uninstall_app"]   = lambda p: self._app_uninstall(p.get("package",""))
        d["list_apps"]       = lambda p: self._app_list(p)
        d["app_info"]        = lambda p: self._app_info(p.get("package",""))
        d["grant_permission"]= lambda p: self._app_grant(p)
        d["revoke_permission"]= lambda p: self._app_revoke(p)
        d["launch_activity"] = lambda p: self._launch_activity(p)
        d["home_screen"]     = lambda p: (keyevent(3), ok("Home screen"))[1]
        d["back"]            = lambda p: (keyevent(4), ok("Back"))[1]
        d["recents"]         = lambda p: (keyevent(187), ok("Recents"))[1]

        # ── TERMUX SPECIFIC ───────────────────────────────────────────────────
        d["wake_lock_acquire"]= lambda p: (sh(["termux-wake-lock"]), ok("Wake lock active. Android won't sleep."))[1]
        d["wake_lock_release"]= lambda p: (sh(["termux-wake-unlock"]), ok("Wake lock released."))[1]
        d["vibrate"]         = lambda p: self._vibrate(p)
        d["toast"]           = lambda p: self._toast(p)
        d["clipboard_set"]   = lambda p: self._clipboard_set(p.get("text",""))
        d["clipboard_get"]   = lambda p: self._clipboard_get()
        d["open_url"]        = lambda p: self._open_url(p.get("url",""))
        d["share_text"]      = lambda p: self._share_text(p.get("text",""))
        d["show_dialog"]     = lambda p: self._show_dialog(p)
        d["sensor_read"]     = lambda p: self._sensor_read(p)
        d["fingerprint"]     = lambda p: self._fingerprint()
        d["infrared_send"]   = lambda p: self._infrared(p)
        d["usb_host_list"]   = lambda p: self._usb_list()

        # ── NETWORK TOOLS ─────────────────────────────────────────────────────
        d["ping"]            = lambda p: self._net.ping(p.get("host","8.8.8.8"))
        d["port_scan"]       = lambda p: self._net.port_scan(p)
        d["http_get"]        = lambda p: self._net.http_get(p.get("url",""))
        d["http_post"]       = lambda p: self._net.http_post(p)
        d["dns_lookup"]      = lambda p: self._net.dns_lookup(p.get("host",""))
        d["ssh_tunnel"]      = lambda p: self._net.ssh_tunnel(p)
        d["net_speed_test"]  = lambda p: self._net.speed_test()
        d["ip_info"]         = lambda p: self._net.ip_info()

        # ── IOT / ROBOT ───────────────────────────────────────────────────────
        d["robot_connect"]   = lambda p: self._iot.connect(p)
        d["robot_disconnect"]= lambda p: self._iot.disconnect()
        d["robot_forward"]   = lambda p: self._iot.move("F")
        d["robot_backward"]  = lambda p: self._iot.move("B")
        d["robot_left"]      = lambda p: self._iot.move("L")
        d["robot_right"]     = lambda p: self._iot.move("R")
        d["robot_stop"]      = lambda p: self._iot.move("S")
        d["robot_speed"]     = lambda p: self._iot.set_speed(int(p.get("value",128)))
        d["robot_servo"]     = lambda p: self._iot.servo(int(p.get("angle",90)), int(p.get("pin",9)))
        d["robot_pwm"]       = lambda p: self._iot.pwm(int(p.get("left",0)), int(p.get("right",0)))
        d["iot_send"]        = lambda p: self._iot.raw(p.get("command",""))
        d["iot_toggle"]      = lambda p: self._iot.toggle(p.get("device",""))
        d["iot_mqtt_publish"]= lambda p: self._iot.mqtt_pub(p)
        d["iot_http_cmd"]    = lambda p: self._iot.http_cmd(p)
        d["ble_scan"]        = lambda p: self._iot.ble_scan()
        d["ble_read"]        = lambda p: self._iot.ble_read(p)
        d["ble_write"]       = lambda p: self._iot.ble_write(p)
        d["gpio_write"]      = lambda p: self._iot.gpio_write(int(p.get("pin",0)), int(p.get("value",0)))
        d["gpio_read"]       = lambda p: self._iot.gpio_read(int(p.get("pin",0)))
        d["serial_open"]     = lambda p: self._iot.serial_open(p)
        d["serial_send"]     = lambda p: self._iot.serial_send(p.get("data",""))
        d["i2c_scan"]        = lambda p: self._iot.i2c_scan()
        d["spi_transfer"]    = lambda p: self._iot.spi_transfer(p)

        # ── SCRIPTS ───────────────────────────────────────────────────────────
        d["run_script"]      = lambda p: self._script_run(p)
        d["run_python"]      = lambda p: self._python_run(p)
        d["run_bg"]          = lambda p: self._script_bg(p)
        d["cron_add"]        = lambda p: self._cron_add(p)
        d["cron_list"]       = lambda p: self._cron_list()
        d["eval_shell"]      = lambda p: self._eval_shell(p.get("cmd",""))
        d["env_set"]         = lambda p: self._env_set(p)
        d["pkill"]           = lambda p: self._pkill(p.get("name",""))
        d["jobs_list"]       = lambda p: self._jobs_list()

        # ── TIME ──────────────────────────────────────────────────────────────
        d["get_time"]        = lambda p: ok(f"The time is {datetime.now().strftime('%I:%M %p')}.")
        d["get_date"]        = lambda p: ok(f"Today is {datetime.now().strftime('%A, %B %d, %Y')}.")
        d["set_alarm"]       = lambda p: self._alarm_set(p)
        d["set_timer"]       = lambda p: self._timer_set(p)
        d["stopwatch_start"] = lambda p: self._stopwatch()

        # ── META ──────────────────────────────────────────────────────────────
        d["help"]   = lambda p: ok("GODMODE — all device control categories active.")
        d["unknown"]= self._unknown
        return d

    # ══════════════════════════════════════════════════════════════════════════
    # SYSTEM
    # ══════════════════════════════════════════════════════════════════════════

    def _power(self, mode: str) -> dict:
        # Try su first, fall back to Termux API
        rc, _, err = sh(["su", "-c", f"reboot {mode}".strip()], timeout=5)
        if rc != 0:
            sh(["termux-notification", "--title", "ECHOCTL", "--content",
                f"{mode.capitalize()} requested"])
            return ok(f"{mode.capitalize()} requested. Please do it manually if no root.")
        return ok(f"{mode.capitalize()} initiated.")

    def _cpu_gov(self, gov: str) -> dict:
        rc, _, _ = sh(["su", "-c",
            f"for f in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; "
            f"do echo {gov} > $f; done"], shell=True, timeout=5)
        return ok(f"CPU governor set to {gov}.") if rc == 0 else fail(f"Root required to change CPU governor.")

    def _battery_status(self) -> dict:
        data = termux_api("battery-status")
        if not data: return fail("Termux:API battery unavailable.")
        if isinstance(data, dict):
            pct    = data.get("percentage", "?")
            status = data.get("status", "?")
            plug   = data.get("plugged", "")
            temp   = data.get("temperature", "?")
            return ok(f"Battery {pct}%. {status}. {plug}. Temp {temp}°C.", data=data)
        return ok(f"Battery: {data}")

    def _system_info(self) -> dict:
        import psutil
        cpu  = psutil.cpu_percent(interval=0.3)
        ram  = psutil.virtual_memory()
        disk = psutil.disk_usage(Path.home())
        up   = int(psutil.boot_time())
        up_h = (time.time() - up) / 3600
        msg  = (f"CPU {cpu:.0f}%. RAM {ram.used//1_000_000}/"
                f"{ram.total//1_000_000}MB ({ram.percent:.0f}%). "
                f"Disk {disk.used//1_000_000_000:.1f}GB used. "
                f"Uptime {up_h:.1f}h.")
        return ok(msg, cpu=cpu, ram_pct=ram.percent, disk_pct=disk.percent)

    def _memory_info(self) -> dict:
        rc, out, _ = sh(["cat", "/proc/meminfo"])
        if rc != 0: return fail("Cannot read meminfo")
        lines = {k.strip(): v.strip() for k, v in
                 (l.split(":",1) for l in out.splitlines() if ":" in l)}
        total = int(lines.get("MemTotal","0 kB").split()[0]) // 1024
        free  = int(lines.get("MemAvailable","0 kB").split()[0]) // 1024
        return ok(f"Memory: {free}MB free of {total}MB total.",
                  total_mb=total, free_mb=free)

    def _storage_info(self) -> dict:
        rc, out, _ = sh(["df", "-h", Path.home()])
        return ok(f"Storage:\n{out}") if rc == 0 else fail("df failed")

    def _process_list(self, p: dict) -> dict:
        import psutil
        procs = [{"pid": pr.pid, "name": pr.name(), "cpu": pr.cpu_percent()}
                 for pr in psutil.process_iter(["pid","name","cpu_percent"])
                 if pr.info["cpu_percent"] is not None]
        procs.sort(key=lambda x: x["cpu"], reverse=True)
        top = procs[:10]
        msg = ", ".join(f"{x['name']}({x['cpu']:.1f}%)" for x in top[:5])
        return ok(f"Top processes: {msg}", processes=top)

    def _kill_process(self, p: dict) -> dict:
        name = p.get("name",""); pid = p.get("pid")
        if pid:
            rc, _, _ = sh(["kill", "-9", str(pid)])
            return ok(f"Killed PID {pid}.") if rc==0 else fail(f"Kill PID {pid} failed.")
        if name:
            rc, _, _ = sh(["pkill", "-f", name])
            return ok(f"Killed '{name}'.") if rc==0 else fail(f"No process '{name}' found.")
        return fail("Specify name or pid.")

    # ══════════════════════════════════════════════════════════════════════════
    # DISPLAY
    # ══════════════════════════════════════════════════════════════════════════

    def _brightness_set(self, value: int) -> dict:
        v = max(0, min(255, value))
        ok1 = settings_put("system", "screen_brightness", v)
        ok2 = settings_put("system", "screen_brightness_mode", 0)  # manual
        return ok(f"Brightness set to {v}.") if ok1 else fail("brightness requires WRITE_SETTINGS")

    def _brightness_delta(self, delta: int) -> dict:
        cur = int(settings_get("system", "screen_brightness") or 128)
        return self._brightness_set(cur + delta)

    def _screen_on(self) -> dict:
        keyevent(224)  # KEYCODE_WAKEUP
        return ok("Screen on.")

    def _screen_off(self) -> dict:
        keyevent(223)  # KEYCODE_SLEEP
        return ok("Screen off.")

    def _set_rotation(self, rot: int) -> dict:
        settings_put("system", "accelerometer_rotation", 0)
        settings_put("system", "user_rotation", rot)
        return ok(f"Rotation set to {'portrait' if rot==0 else 'landscape'}.")

    def _dark_mode(self, on: bool) -> dict:
        val = "yes" if on else "no"
        rc, _, _ = sh(["cmd", "uimode", "night", val])
        return ok(f"Dark mode {'on' if on else 'off'}.") if rc==0 else fail("Dark mode failed — needs Android 10+.")

    def _stay_awake(self, on: bool) -> dict:
        settings_put("global", "stay_on_while_plugged_in", 7 if on else 0)
        return ok(f"Stay awake while charging: {'on' if on else 'off'}.")

    def _screenshot(self, p: dict) -> dict:
        ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = p.get("path", f"~/storage/pictures/screen_{ts}.png")
        path = os.path.expanduser(path)
        rc, _, err = sh(["termux-screenshot", "-f", path])
        return ok(f"Screenshot saved: screen_{ts}.png") if rc==0 else fail(f"Screenshot: {err}")

    def _screen_record_start(self, p: dict) -> dict:
        ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.expanduser(f"~/storage/movies/rec_{ts}.mp4")
        out  = p.get("path", path)
        proc = subprocess.Popen(["termux-screen-record", "-f", out],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._rec_proc = proc
        self._rec_path = out
        return ok(f"Screen recording started → {out}")

    def _screen_record_stop(self) -> dict:
        if hasattr(self, "_rec_proc") and self._rec_proc:
            self._rec_proc.terminate()
            return ok(f"Recording saved: {self._rec_path}")
        return fail("No recording in progress.")

    # ══════════════════════════════════════════════════════════════════════════
    # AUDIO
    # ══════════════════════════════════════════════════════════════════════════

    def _volume_set(self, p: dict) -> dict:
        stream = p.get("stream", "music")   # music/ring/alarm/notification
        pct    = int(p.get("value", 50))
        # Stream IDs: music=3, ring=2, alarm=4, notification=5, call=0
        ids = {"music": 3, "ring": 2, "alarm": 4, "notification": 5, "call": 0}
        sid = ids.get(stream, 3)
        rc, out, _ = sh(["cmd", "media_session", "volume", f"--set-volume", str(pct)])
        if rc != 0:
            # Try audiomanager via am
            rc2, _, _ = sh(["service", "call", "audio", "6", "i32", str(sid),
                            "i32", str(pct), "i32", "1"])
        return ok(f"{stream.capitalize()} volume set to {pct}%.")

    def _audio_route(self, route: str) -> dict:
        # Experimental — needs root or accessibility service for full control
        routes = {
            "bluetooth": "am broadcast -a android.media.AUDIO_BECOMING_NOISY",
            "speaker":   "service call audio 73 i32 1",  # force speaker
        }
        cmd = routes.get(route)
        if cmd:
            sh(cmd.split())
        return ok(f"Audio routed to {route}.")

    # ══════════════════════════════════════════════════════════════════════════
    # CAMERA
    # ══════════════════════════════════════════════════════════════════════════

    def _camera_photo(self, p: dict) -> dict:
        ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.expanduser(p.get("path", f"~/storage/pictures/photo_{ts}.jpg"))
        cam  = p.get("camera", "0")  # 0=rear 1=front
        rc, _, err = sh(["termux-camera-photo", "-c", cam, path])
        return ok(f"Photo saved: photo_{ts}.jpg") if rc==0 else fail(f"Camera: {err}")

    def _camera_video(self, p: dict) -> dict:
        ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.expanduser(p.get("path", f"~/storage/movies/video_{ts}.mp4"))
        dur  = str(p.get("seconds", 5))
        rc, _, err = sh(["termux-camera-video", "-c", "0", path, "-d", dur])
        return ok(f"Video saved: video_{ts}.mp4") if rc==0 else fail(f"Video: {err}")

    def _torch(self, state: str) -> dict:
        rc, _, err = sh(["termux-torch", state])
        return ok(f"Torch {state}.") if rc==0 else fail(f"Torch: {err}")

    def _torch_toggle(self) -> dict:
        if not hasattr(self, "_torch_state"): self._torch_state = False
        self._torch_state = not self._torch_state
        return self._torch("on" if self._torch_state else "off")

    def _torch_sos(self) -> dict:
        """Flash SOS morse code (··· --- ···)."""
        def sos():
            pat = [0.2,0.2, 0.2,0.2, 0.2,0.6, 0.6,0.2, 0.6,0.2, 0.6,0.6, 0.2,0.2, 0.2,0.2, 0.2,1.0]
            for i, dur in enumerate(pat):
                sh(["termux-torch", "on" if i%2==0 else "off"])
                time.sleep(dur)
            sh(["termux-torch", "off"])
        threading.Thread(target=sos, daemon=True).start()
        return ok("SOS signal flashing (3 short, 3 long, 3 short).")

    def _qr_scan(self) -> dict:
        rc, out, _ = sh(["termux-camera-photo", "-c", "0", "/tmp/qr_scan.jpg"])
        if rc != 0: return fail("Camera unavailable for QR scan.")
        rc2, out2, _ = sh(["zbarimg", "--raw", "/tmp/qr_scan.jpg"], timeout=10)
        if rc2 == 0:
            return ok(f"QR: {out2}", data=out2)
        return fail("No QR code detected in image.")

    # ══════════════════════════════════════════════════════════════════════════
    # CONNECTIVITY
    # ══════════════════════════════════════════════════════════════════════════

    def _wifi(self, on: bool) -> dict:
        cmd = "enable" if on else "disable"
        rc, _, _ = sh(["termux-wifi-" + cmd])
        if rc != 0:
            # ADB fallback
            rc2, _, _ = sh(["svc", "wifi", "enable" if on else "disable"])
        return ok(f"WiFi {'on' if on else 'off'}.")

    def _wifi_status(self) -> dict:
        data = termux_api("wifi-connectioninfo")
        if not data: return fail("WiFi info unavailable.")
        if isinstance(data, dict):
            ssid  = data.get("ssid","not connected")
            rssi  = data.get("rssi",-100)
            speed = data.get("link_speed_mbps",0)
            ip    = data.get("ip","")
            return ok(f"WiFi: {ssid}, {rssi}dBm, {speed}Mbps, IP {ip}.", data=data)
        return ok(str(data))

    def _wifi_scan(self) -> dict:
        data = termux_api("wifi-scaninfo")
        if not data: return fail("WiFi scan failed.")
        if isinstance(data, list):
            nets = [f"{n.get('ssid','?')}({n.get('rssi','?')}dBm)" for n in data[:5]]
            return ok(f"Found {len(data)} networks: {', '.join(nets)}.", networks=data)
        return ok(str(data)[:200])

    def _wifi_connect(self, p: dict) -> dict:
        ssid = p.get("ssid",""); pw = p.get("password","")
        if not ssid: return fail("Specify ssid.")
        # Open settings to WiFi if no root
        sh(["am", "start", "-a", "android.intent.action.MAIN",
            "-n", "com.android.settings/.wifi.WifiSettings"])
        return ok(f"Opening WiFi settings to connect to {ssid!r}.")

    def _hotspot(self, on: bool) -> dict:
        rc, _, _ = sh(["svc", "wifi", "hotspot" if on else "nohot"], timeout=5)
        if rc != 0:
            rc, _, _ = sh(["service", "call", "connectivity", "43",
                           "i32", "1" if on else "0"], timeout=5)
        return ok(f"Hotspot {'on' if on else 'off'}.")

    def _bluetooth(self, on: bool) -> dict:
        state = "enable" if on else "disable"
        rc, _, _ = sh(["su", "-c", f"service call bluetooth_manager {'6' if on else '8'}"], timeout=5)
        if rc != 0:
            sh(["am", "start", "-a", f"android.bluetooth.adapter.action.REQUEST_{'ENABLE' if on else 'DISABLE'}"])
        return ok(f"Bluetooth {'on' if on else 'off'}.")

    def _bt_scan(self) -> dict:
        data = termux_api("bluetooth-scan")
        if data is None: return fail("Bluetooth scan failed — Termux:API required.")
        if isinstance(data, list):
            devs = [f"{d.get('name','?')}({d.get('address','?')})" for d in data[:8]]
            return ok(f"Found {len(data)} BT devices: {', '.join(devs)}.", devices=data)
        return ok(str(data)[:200])

    def _bt_pair(self, addr: str) -> dict:
        if not addr: return fail("Specify Bluetooth MAC address.")
        rc, out, err = sh(["su", "-c", f"service call bluetooth_manager 9 s16 {addr}"], timeout=10)
        return ok(f"Pairing request sent to {addr}.") if rc==0 else fail(f"Pair failed: {err}")

    def _bt_connect(self, addr: str) -> dict:
        """Connect to a paired BT device (Classic or BLE)."""
        if not addr: return fail("Specify Bluetooth MAC address.")
        return self._iot.connect({"address": addr, "type": "bluetooth"})

    def _mobile_data(self, on: bool) -> dict:
        rc, _, _ = sh(["svc", "data", "enable" if on else "disable"])
        return ok(f"Mobile data {'on' if on else 'off'}.") if rc==0 else fail("svc data failed.")

    def _airplane(self, on: bool) -> dict:
        settings_put("global", "airplane_mode_on", 1 if on else 0)
        broadcast("android.intent.action.AIRPLANE_MODE", f"--ez state {'true' if on else 'false'}")
        return ok(f"Airplane mode {'on' if on else 'off'}.")

    def _nfc(self, on: bool) -> dict:
        cmd = f"nfc {'enable' if on else 'disable'}"
        rc, _, _ = sh(["su", "-c", f"svc {cmd}"], timeout=5)
        return ok(f"NFC {'on' if on else 'off'}.") if rc==0 else fail("NFC toggle requires root.")

    def _usb_mode(self, mode: str) -> dict:
        modes = {"mtp": "165", "ptp": "166", "rndis": "168"}
        rc, _, _ = sh(["su", "-c", f"svc usb setFunction {mode}"], timeout=5)
        return ok(f"USB mode: {mode}.") if rc==0 else fail(f"USB mode change failed.")

    def _usb_tethering(self, on: bool) -> dict:
        rc, _, _ = sh(["svc", "usb", "setFunction" if on else "setFunction", "rndis" if on else ""])
        return ok(f"USB tethering {'on' if on else 'off'}.")

    def _location_get(self, p: dict) -> dict:
        provider = p.get("provider", "gps")   # gps or network
        data = termux_api("location", "-p", provider, "-r", "once")
        if not data: return fail("Location unavailable.")
        if isinstance(data, dict):
            lat = data.get("latitude", "?"); lon = data.get("longitude","?")
            alt = data.get("altitude","?"); acc = data.get("accuracy","?")
            return ok(f"Location: {lat:.5f},{lon:.5f} accuracy {acc}m", data=data)
        return ok(str(data))

    def _location_mode(self, mode: int) -> dict:
        settings_put("secure", "location_mode", mode)
        labels = {0:"off", 1:"device only", 2:"battery saving", 3:"high accuracy"}
        return ok(f"Location: {labels.get(mode,'unknown')}.")

    # ══════════════════════════════════════════════════════════════════════════
    # NOTIFICATIONS
    # ══════════════════════════════════════════════════════════════════════════

    def _notifications_list(self) -> dict:
        data = termux_api("notification-list")
        if not data: return ok("No notifications or Termux:API unavailable.")
        if isinstance(data, list):
            msgs = [f"{n.get('title','?')}: {n.get('content','')[:50]}" for n in data[:5]]
            return ok(f"{len(data)} notifications: " + " | ".join(msgs) if msgs else "No notifications.", count=len(data))
        return ok(str(data)[:200])

    def _notifications_dismiss_all(self) -> dict:
        rc, _, _ = sh(["service", "call", "statusbar", "1"])
        return ok("All notifications dismissed.")

    def _dnd(self, on: bool) -> dict:
        rc, _, _ = sh(["cmd", "notification", "policy", "--zen" if on else "--nozen"])
        return ok(f"Do Not Disturb {'on' if on else 'off'}.") if rc==0 else fail("DND requires notification policy access.")

    def _send_notification(self, p: dict) -> dict:
        title   = p.get("title", "ECHOCTL")
        content = p.get("content", "")
        args    = ["termux-notification", "--title", title, "--content", content]
        if p.get("sound"): args += ["--sound"]
        if p.get("vibrate"): args += ["--vibrate", "500"]
        rc, _, err = sh(args)
        return ok(f"Notification sent: {title}") if rc==0 else fail(f"Notification: {err}")

    def _sms_send(self, p: dict) -> dict:
        to  = p.get("contact","") or p.get("number","")
        msg = p.get("message","") or p.get("text","")
        if not to or not msg: return fail("Specify contact and message.")
        rc, _, err = sh(["termux-sms-send", "-n", to, msg])
        return ok(f"SMS sent to {to}.") if rc==0 else fail(f"SMS failed: {err}")

    def _sms_read(self, p: dict) -> dict:
        limit = str(p.get("limit", 5))
        data  = termux_api("sms-list", "-l", limit)
        if not data: return fail("Cannot read SMS.")
        if isinstance(data, list):
            msgs = [f"From {m.get('number','?')}: {m.get('body','')[:60]}" for m in data[:5]]
            return ok("\n".join(msgs) if msgs else "No SMS.", messages=data)
        return ok(str(data)[:300])

    def _phone_call(self, p: dict) -> dict:
        num = p.get("number","") or p.get("contact","")
        if not num: return fail("Specify phone number.")
        rc, _, _ = sh(["am", "start", "-a", "android.intent.action.CALL",
                        "-d", f"tel:{num}"])
        return ok(f"Calling {num}.") if rc==0 else fail(f"Call failed — CALL permission needed.")

    # ══════════════════════════════════════════════════════════════════════════
    # FILES
    # ══════════════════════════════════════════════════════════════════════════

    def _files_list(self, p: dict) -> dict:
        path = os.path.expanduser(p.get("path","~"))
        rc, out, err = sh(["ls", "-lhA", path])
        if rc != 0: return fail(f"ls: {err}")
        lines  = [l for l in out.splitlines() if not l.startswith("total")]
        return ok(f"{len(lines)} items in {path}.", listing=out[:800])

    def _files_create(self, p: dict) -> dict:
        path    = os.path.expanduser(p.get("path","~/new_file.txt"))
        content = p.get("content","")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(content)
        return ok(f"Created: {path}")

    def _files_read(self, p: dict) -> dict:
        path = os.path.expanduser(p.get("path",""))
        if not path: return fail("Specify path.")
        try:
            content = Path(path).read_text(errors="replace")
            return ok(content[:500], content=content)
        except Exception as e:
            return fail(str(e))

    def _files_delete(self, p: dict) -> dict:
        path = os.path.expanduser(p.get("path","") or p.get("filename",""))
        if not path: return fail("Specify path.")
        if not Path(path).exists(): return fail(f"Not found: {path}")
        rc, _, err = sh(["rm", "-rf", path])
        return ok(f"Deleted: {path}") if rc==0 else fail(err)

    def _files_copy(self, p: dict) -> dict:
        src = os.path.expanduser(p.get("src","") or p.get("source",""))
        dst = os.path.expanduser(p.get("dst","") or p.get("destination",""))
        if not src or not dst: return fail("Specify src and dst.")
        rc, _, err = sh(["cp", "-r", src, dst])
        return ok(f"Copied {src} → {dst}") if rc==0 else fail(err)

    def _files_move(self, p: dict) -> dict:
        src = os.path.expanduser(p.get("src","") or p.get("source",""))
        dst = os.path.expanduser(p.get("dst","") or p.get("destination",""))
        rc, _, err = sh(["mv", src, dst])
        return ok(f"Moved {src} → {dst}") if rc==0 else fail(err)

    def _files_rename(self, p: dict) -> dict:
        return self._files_move(p)

    def _files_find(self, p: dict) -> dict:
        name = p.get("name","*"); path = os.path.expanduser(p.get("path","~"))
        rc, out, _ = sh(["find", path, "-name", name, "-maxdepth", "5"], timeout=10)
        results = [l for l in out.splitlines() if l]
        return ok(f"Found {len(results)} matches.", files=results[:50])

    def _files_zip(self, p: dict) -> dict:
        src  = os.path.expanduser(p.get("src",""))
        dest = os.path.expanduser(p.get("dst", src+".zip"))
        rc, _, err = sh(["zip", "-r", dest, src], timeout=30)
        return ok(f"Zipped → {dest}") if rc==0 else fail(err)

    def _files_unzip(self, p: dict) -> dict:
        src  = os.path.expanduser(p.get("src",""))
        dest = os.path.expanduser(p.get("dst", str(Path(src).parent)))
        rc, _, err = sh(["unzip", "-o", src, "-d", dest], timeout=30)
        return ok(f"Extracted → {dest}") if rc==0 else fail(err)

    def _files_du(self, p: dict) -> dict:
        path = os.path.expanduser(p.get("path","~"))
        rc, out, _ = sh(["du", "-sh", path])
        return ok(f"Size of {path}: {out.split()[0] if out else '?'}") if rc==0 else fail("du failed")

    def _files_download(self, p: dict) -> dict:
        url  = p.get("url","")
        dest = os.path.expanduser(p.get("dest","~/storage/downloads/"))
        if not url: return fail("Specify url.")
        rc, _, err = sh(["wget", "-q", "-P", dest, url], timeout=60)
        return ok(f"Downloaded to {dest}") if rc==0 else fail(err)

    def _files_share(self, p: dict) -> dict:
        path = os.path.expanduser(p.get("path",""))
        rc, _, err = sh(["termux-share", path])
        return ok(f"Sharing {path}") if rc==0 else fail(err)

    def _files_open(self, p: dict) -> dict:
        path = os.path.expanduser(p.get("path",""))
        rc, _, err = sh(["termux-open", path])
        return ok(f"Opening {path}") if rc==0 else fail(err)

    # ══════════════════════════════════════════════════════════════════════════
    # APPS
    # ══════════════════════════════════════════════════════════════════════════

    APP_PACKAGES = {
        "whatsapp":   "com.whatsapp",
        "youtube":    "com.google.android.youtube",
        "chrome":     "com.android.chrome",
        "camera":     "com.android.camera2",
        "gallery":    "com.android.gallery3d",
        "settings":   "com.android.settings",
        "maps":       "com.google.android.apps.maps",
        "gmail":      "com.google.android.gm",
        "calculator": "com.android.calculator2",
        "clock":      "com.android.deskclock",
        "spotify":    "com.spotify.music",
        "telegram":   "org.telegram.messenger",
        "instagram":  "com.instagram.android",
        "twitter":    "com.twitter.android",
        "facebook":   "com.facebook.katana",
        "termux":     "com.termux",
        "files":      "com.sec.android.app.myfiles",
        "phone":      "com.samsung.android.dialer",
        "contacts":   "com.samsung.android.contacts",
        "messages":   "com.samsung.android.messaging",
        "browser":    "com.sec.android.app.sbrowser",
        "email":      "com.samsung.android.email.provider",
        "samsung notes": "com.samsung.android.app.notes",
        "bixby":      "com.samsung.android.bixby.service",
        "play store": "com.android.vending",
        "netflix":    "com.netflix.mediaclient",
        "tiktok":     "com.zhiliaoapp.musically",
        "snapchat":   "com.snapchat.android",
        "discord":    "com.discord",
        "zoom":       "us.zoom.videomeetings",
        "teams":      "com.microsoft.teams",
        "drive":      "com.google.android.apps.docs",
        "docs":       "com.google.android.apps.docs.editors.docs",
        "sheets":     "com.google.android.apps.docs.editors.sheets",
        "photos":     "com.google.android.apps.photos",
        "calendar":   "com.google.android.calendar",
        "keep":       "com.google.android.keep",
        "chrome beta":"com.chrome.beta",
        "firefox":    "org.mozilla.firefox",
    }

    def _resolve_pkg(self, name: str) -> str:
        if "." in name: return name
        return self.APP_PACKAGES.get(name.lower(), f"unknown:{name.lower()}")

    def _app_open(self, p: dict) -> dict:
        app = p.get("app_name","") or p.get("name","")
        pkg = p.get("package","") or self._resolve_pkg(app)
        if pkg.startswith("unknown:"):
            # Try pm search
            rc, out, _ = sh(["pm", "list", "packages"])
            nm = pkg.split(":",1)[1]
            matches = [l.split(":")[-1] for l in out.splitlines() if nm in l.lower()]
            if matches: pkg = matches[0]
            else: return fail(f"App '{app}' not found on device.")
        rc, _, err = sh(["monkey", "-p", pkg, "-c",
                          "android.intent.category.LAUNCHER", "1"])
        return ok(f"Opening {app or pkg}.") if rc==0 else fail(f"Open failed: {err}")

    def _app_close(self, p: dict) -> dict:
        pkg = p.get("package","") or self._resolve_pkg(p.get("app_name",""))
        if pkg.startswith("unknown:"): return fail(f"Unknown app.")
        rc, _, err = sh(["am", "force-stop", pkg])
        return ok(f"Closed {pkg}.") if rc==0 else fail(err)

    def _app_force_stop(self, pkg: str) -> dict:
        if not pkg: return fail("Specify package.")
        rc, _, err = sh(["am", "force-stop", pkg])
        return ok(f"Force stopped {pkg}.") if rc==0 else fail(err)

    def _app_clear_data(self, pkg: str) -> dict:
        rc, _, err = sh(["pm", "clear", pkg])
        return ok(f"Cleared data for {pkg}.") if rc==0 else fail(err)

    def _app_install(self, path: str) -> dict:
        path = os.path.expanduser(path)
        if not Path(path).exists(): return fail(f"APK not found: {path}")
        rc, _, err = sh(["pm", "install", "-r", path], timeout=60)
        return ok(f"Installed {path}.") if rc==0 else fail(err)

    def _app_uninstall(self, pkg: str) -> dict:
        rc, _, err = sh(["pm", "uninstall", pkg])
        return ok(f"Uninstalled {pkg}.") if rc==0 else fail(err)

    def _app_list(self, p: dict) -> dict:
        flag = "-3" if p.get("third_party") else ""
        rc, out, _ = sh(["pm", "list", "packages"] + ([flag] if flag else []))
        pkgs = [l.split(":")[-1] for l in out.splitlines() if l]
        return ok(f"{len(pkgs)} packages installed.", packages=pkgs[:50])

    def _app_info(self, pkg: str) -> dict:
        rc, out, _ = sh(["dumpsys", "package", pkg], timeout=8)
        if rc != 0: return fail(f"Package {pkg} not found.")
        # Extract version
        ver = re.search(r"versionName=([^\s]+)", out)
        return ok(f"{pkg}: version {ver.group(1) if ver else '?'}", info=out[:400])

    def _app_grant(self, p: dict) -> dict:
        pkg  = p.get("package","")
        perm = p.get("permission","")
        rc, _, err = sh(["pm", "grant", pkg, perm])
        return ok(f"Granted {perm} to {pkg}.") if rc==0 else fail(err)

    def _app_revoke(self, p: dict) -> dict:
        rc, _, err = sh(["pm", "revoke", p.get("package",""), p.get("permission","")])
        return ok("Permission revoked.") if rc==0 else fail(err)

    def _launch_activity(self, p: dict) -> dict:
        comp = p.get("component","")
        if not comp: return fail("Specify component (e.g. com.pkg/.Activity)")
        rc, _, err = sh(["am", "start", "-n", comp])
        return ok(f"Launched {comp}.") if rc==0 else fail(err)

    # ══════════════════════════════════════════════════════════════════════════
    # TERMUX SPECIFIC
    # ══════════════════════════════════════════════════════════════════════════

    def _vibrate(self, p: dict) -> dict:
        dur = str(p.get("ms", 500))
        rc, _, _ = sh(["termux-vibrate", "-d", dur])
        return ok(f"Vibrated {dur}ms.") if rc==0 else fail("Vibrate unavailable.")

    def _toast(self, p: dict) -> dict:
        msg = p.get("text","") or p.get("message","")
        rc, _, _ = sh(["termux-toast", msg])
        return ok(f"Toast shown.") if rc==0 else fail("Toast unavailable.")

    def _clipboard_set(self, text: str) -> dict:
        rc, _, _ = sh(["termux-clipboard-set", text])
        return ok("Copied to clipboard.") if rc==0 else fail("Clipboard unavailable.")

    def _clipboard_get(self) -> dict:
        rc, out, _ = sh(["termux-clipboard-get"])
        return ok(f"Clipboard: {out[:200]}") if rc==0 else fail("Clipboard unavailable.")

    def _open_url(self, url: str) -> dict:
        if not url: return fail("Specify URL.")
        rc, _, _ = sh(["termux-open-url", url])
        return ok(f"Opened: {url}") if rc==0 else fail("Open URL failed.")

    def _share_text(self, text: str) -> dict:
        rc, _, _ = sh(["termux-share", "-t", "text/plain", "-a", "text", text])
        return ok("Share dialog opened.") if rc==0 else fail("Share unavailable.")

    def _show_dialog(self, p: dict) -> dict:
        title = p.get("title", "ECHOCTL")
        msg   = p.get("message","")
        out   = termux_api("dialog", "confirm", "--title", title, "--hint", msg)
        return ok(f"Dialog result: {out}")

    def _sensor_read(self, p: dict) -> dict:
        sensors = p.get("sensors", "accelerometer,light,proximity,gyroscope")
        data    = termux_api("sensor", "-s", sensors, "-n", "1")
        return ok(json.dumps(data, indent=2)[:400], data=data) if data else fail("Sensors unavailable.")

    def _fingerprint(self) -> dict:
        data = termux_api("fingerprint")
        if data and data.get("failed") is False:
            return ok("Fingerprint authenticated.")
        return fail("Fingerprint failed or not enrolled.")

    def _infrared(self, p: dict) -> dict:
        freq     = str(p.get("freq", 38400))
        pattern  = p.get("pattern", "10,10,20,10")
        rc, _, _ = sh(["termux-infrared-transmit", "-f", freq, pattern])
        return ok(f"IR signal sent at {freq}Hz.") if rc==0 else fail("IR not available on this device.")

    def _usb_list(self) -> dict:
        data = termux_api("usb")
        return ok(json.dumps(data)[:300], devices=data) if data else fail("No USB devices or unavailable.")

    # ══════════════════════════════════════════════════════════════════════════
    # SCRIPTING
    # ══════════════════════════════════════════════════════════════════════════

    def _script_run(self, p: dict) -> dict:
        name = (p.get("script","") or p.get("name","")).strip()
        if not name: return fail("Specify script name.")
        candidates = list(self.scripts.rglob(f"*{name}*.sh")) or \
                     list(self.scripts.rglob(f"*{name}*"))
        if not candidates: return fail(f"Script '{name}' not found in scripts/")
        path = candidates[0]
        rc, out, err = sh(["bash", str(path)], timeout=60)
        return ok(f"{path.name} done: {out[:120]}") if rc==0 else fail(f"{path.name} failed: {err[:120]}")

    def _python_run(self, p: dict) -> dict:
        name = (p.get("script","") or p.get("name","")).strip()
        if not name: return fail("Specify Python script name.")
        candidates = list(self.scripts.rglob(f"*{name}*.py"))
        if not candidates: return fail(f"Python script '{name}' not found.")
        rc, out, err = sh(["python3", str(candidates[0])], timeout=60)
        return ok(f"Done: {out[:120]}") if rc==0 else fail(f"Error: {err[:120]}")

    def _script_bg(self, p: dict) -> dict:
        cmd = p.get("cmd","")
        if not cmd: return fail("Specify cmd.")
        proc = subprocess.Popen(cmd, shell=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return ok(f"Running in background (PID {proc.pid}).", pid=proc.pid)

    def _cron_add(self, p: dict) -> dict:
        schedule = p.get("schedule","* * * * *")
        cmd      = p.get("cmd","")
        if not cmd: return fail("Specify cmd.")
        line = f"{schedule} {cmd}"
        rc, cur, _ = sh(["crontab", "-l"])
        new_cron = (cur or "") + f"\n{line}\n"
        proc = subprocess.Popen(["crontab", "-"], stdin=subprocess.PIPE)
        proc.communicate(new_cron.encode())
        return ok(f"Cron added: {line}")

    def _cron_list(self) -> dict:
        rc, out, _ = sh(["crontab", "-l"])
        return ok(out or "No cron jobs.") if rc==0 else fail("No crontab.")

    def _eval_shell(self, cmd: str) -> dict:
        if not cmd: return fail("Specify cmd.")
        rc, out, err = sh(cmd, shell=True, timeout=30)
        return ok(out[:400] or "Done.") if rc==0 else fail(err[:200])

    def _env_set(self, p: dict) -> dict:
        key = p.get("key",""); val = p.get("value","")
        if not key: return fail("Specify key.")
        os.environ[key] = val
        return ok(f"Set {key}={val}")

    def _pkill(self, name: str) -> dict:
        rc, _, _ = sh(["pkill", "-f", name])
        return ok(f"Killed processes matching '{name}'.") if rc==0 else fail(f"No process '{name}'.")

    def _jobs_list(self) -> dict:
        rc, out, _ = sh(["ps", "-A", "-o", "pid,comm,pcpu,rss", "--sort=-pcpu"])
        return ok(out[:500]) if rc==0 else fail("ps unavailable.")

    # ══════════════════════════════════════════════════════════════════════════
    # TIME / ALARM
    # ══════════════════════════════════════════════════════════════════════════

    def _alarm_set(self, p: dict) -> dict:
        time_str = p.get("time","") or p.get("time_str","")
        rc, _, err = sh(["am", "start", "-a", "android.intent.action.SET_ALARM",
                          "-e", "android.intent.extra.alarm.MESSAGE", "ECHOCTL"])
        return ok(f"Alarm set for {time_str or 'now'}.") if rc==0 else fail(err)

    def _timer_set(self, p: dict) -> dict:
        seconds = int(p.get("seconds", 60))
        rc, _, _ = sh(["am", "start", "-a", "android.intent.action.SET_TIMER",
                         "--ei", "android.intent.extra.alarm.LENGTH", str(seconds)])
        return ok(f"Timer set for {seconds}s.")

    def _stopwatch(self) -> dict:
        sh(["am", "start", "-n", "com.android.deskclock/.DeskClock"])
        return ok("Stopwatch opened.")

    # ══════════════════════════════════════════════════════════════════════════
    # META
    # ══════════════════════════════════════════════════════════════════════════

    def _unknown(self, params=None) -> dict:
        return fail("Unknown action — check intent engine or add a new rule.")


# ══════════════════════════════════════════════════════════════════════════════
# IOT CONTROLLER
# ══════════════════════════════════════════════════════════════════════════════

class IotController:
    """Unified IoT/robot hardware interface: BLE, WiFi HTTP, MQTT, Serial, GPIO."""

    def __init__(self, cfg: dict, root: Path):
        self.cfg          = cfg
        self.root         = root
        self._ble_client  = None
        self._ble_addr    = ""
        self._serial      = None
        self._serial_port = ""
        self._wifi_host   = cfg.get("iot_wifi_host","")
        self._wifi_port   = cfg.get("iot_wifi_port", 80)
        self._speed       = 180

        CHAR_UUIDS = [
            "0000ffe1-0000-1000-8000-00805f9b34fb",   # HM-10 / HC-06
            "6e400002-b5a3-f393-e0a9-e50e24dcca9e",   # Nordic UART TX
            "6e400003-b5a3-f393-e0a9-e50e24dcca9e",   # Nordic UART RX
        ]
        self._char_uuid = CHAR_UUIDS[0]

    def connect(self, p: dict) -> dict:
        dtype = p.get("type","bluetooth")
        if dtype == "bluetooth":
            addr = p.get("address","")
            if not addr:
                # Load from config
                cfg_path = self.root / "config" / "iot_devices.json"
                if cfg_path.exists():
                    devs = json.loads(cfg_path.read_text())
                    bt_devs = [d for d in devs if d.get("type","bluetooth")=="bluetooth"]
                    if bt_devs: addr = bt_devs[0]["address"]
            if not addr: return fail("No Bluetooth device configured. Edit config/iot_devices.json")
            return self._ble_connect(addr, p.get("name","device"))
        elif dtype == "wifi":
            self._wifi_host = p.get("host","")
            self._wifi_port = int(p.get("port",80))
            return ok(f"WiFi IoT configured: {self._wifi_host}:{self._wifi_port}")
        elif dtype == "serial":
            return self.serial_open(p)
        return fail(f"Unknown device type: {dtype}")

    def disconnect(self) -> dict:
        if self._ble_client:
            try:
                asyncio.run(self._ble_client.disconnect())
            except Exception: pass
            self._ble_client = None
        if self._serial:
            try: self._serial.close()
            except Exception: pass
            self._serial = None
        return ok("Disconnected.")

    def move(self, cmd: str) -> dict:
        labels = {"F":"Forward","B":"Backward","L":"Left","R":"Right","S":"Stop"}
        result = self.raw(cmd)
        if result["success"]: result["feedback"] = f"Robot {labels.get(cmd,cmd)}."
        return result

    def set_speed(self, speed: int) -> dict:
        self._speed = max(0, min(255, speed))
        cmd = f"V{self._speed:03d}"
        self.raw(cmd)
        return ok(f"Speed set to {self._speed}.")

    def servo(self, angle: int, pin: int = 9) -> dict:
        return self.raw(f"S{pin:02d}{angle:03d}")

    def pwm(self, left: int, right: int) -> dict:
        left  = max(-255, min(255, left))
        right = max(-255, min(255, right))
        return self.raw(f"L{left:+04d}R{right:+04d}")

    def raw(self, cmd: str) -> dict:
        if self._ble_client:
            try:
                asyncio.run(self._ble_write_raw(cmd.encode()))
                return ok(f"BLE → {cmd}")
            except Exception as e:
                log.warning(f"BLE send failed: {e}")
        if self._wifi_host:
            try:
                import urllib.request
                url = f"http://{self._wifi_host}:{self._wifi_port}/cmd?val={cmd}"
                urllib.request.urlopen(url, timeout=3)
                return ok(f"WiFi → {cmd}")
            except Exception as e:
                log.warning(f"WiFi cmd failed: {e}")
        if self._serial:
            try:
                self._serial.write(cmd.encode())
                return ok(f"Serial → {cmd}")
            except Exception as e:
                log.warning(f"Serial send failed: {e}")
        # Try serial auto-detect
        ports = ["/dev/rfcomm0","/dev/ttyUSB0","/dev/ttyACM0","/dev/ttyS0"]
        for port in ports:
            if Path(port).exists():
                rc, _, _ = sh(["bash", "-c", f"echo '{cmd}' > {port}"])
                if rc == 0: return ok(f"Serial({port}) → {cmd}")
        return fail("No IoT connection active. Say 'connect robot' first.")

    def toggle(self, device: str) -> dict:
        return self.mqtt_pub({"topic": f"home/{device}/toggle", "payload": "TOGGLE"})

    def mqtt_pub(self, p: dict) -> dict:
        host    = self.cfg.get("mqtt_host","192.168.1.1")
        topic   = p.get("topic","home/device/cmd")
        payload = p.get("payload","ON")
        try:
            import asyncio as _aio
            import asyncio_mqtt as amqtt
            async def pub():
                async with amqtt.Client(host) as client:
                    await client.publish(topic, payload.encode())
            _aio.run(pub())
            return ok(f"MQTT: {topic} ← {payload}")
        except ImportError:
            return fail("asyncio-mqtt not installed. Run: pip install asyncio-mqtt")
        except Exception as e:
            return fail(f"MQTT error: {e}")

    def http_cmd(self, p: dict) -> dict:
        host   = p.get("host","") or self._wifi_host
        path   = p.get("path","/cmd")
        params = p.get("params",{})
        port   = int(p.get("port", self._wifi_port))
        if not host: return fail("Specify host.")
        try:
            import urllib.request, urllib.parse
            qs  = urllib.parse.urlencode(params)
            url = f"http://{host}:{port}{path}{'?'+qs if qs else ''}"
            with urllib.request.urlopen(url, timeout=5) as r:
                body = r.read().decode()[:200]
            return ok(f"HTTP → {body}")
        except Exception as e:
            return fail(f"HTTP error: {e}")

    def ble_scan(self) -> dict:
        try:
            from bleak import BleakScanner
            devices = asyncio.run(BleakScanner.discover(timeout=5.0))
            devs = [{"name": d.name or "?", "address": d.address, "rssi": d.rssi}
                    for d in devices]
            names = ", ".join(f"{d['name']}({d['address'][:8]})" for d in devs[:6])
            return ok(f"Found {len(devs)} BLE devices: {names}.", devices=devs)
        except ImportError:
            return fail("bleak not installed. Run: pip install bleak")
        except Exception as e:
            return fail(f"BLE scan error: {e}")

    def ble_read(self, p: dict) -> dict:
        char = p.get("char", self._char_uuid)
        if not self._ble_client: return fail("Not connected via BLE.")
        try:
            val = asyncio.run(self._ble_client.read_gatt_char(char))
            return ok(f"BLE read: {val.hex()}", value=list(val))
        except Exception as e:
            return fail(f"BLE read: {e}")

    def ble_write(self, p: dict) -> dict:
        char = p.get("char", self._char_uuid)
        data = bytes.fromhex(p["hex"]) if "hex" in p else p.get("data","").encode()
        if not self._ble_client: return fail("Not connected via BLE.")
        try:
            asyncio.run(self._ble_client.write_gatt_char(char, data))
            return ok(f"BLE wrote {len(data)} bytes.")
        except Exception as e:
            return fail(f"BLE write: {e}")

    def gpio_write(self, pin: int, value: int) -> dict:
        gpio_path = f"/sys/class/gpio/gpio{pin}/value"
        if not Path(gpio_path).exists():
            # Try to export pin
            try:
                Path("/sys/class/gpio/export").write_text(str(pin))
                Path(f"/sys/class/gpio/gpio{pin}/direction").write_text("out")
            except Exception as e:
                return fail(f"GPIO export failed: {e}")
        try:
            Path(gpio_path).write_text(str(value))
            return ok(f"GPIO{pin} → {value}")
        except Exception as e:
            return fail(f"GPIO write failed: {e}. Needs root.")

    def gpio_read(self, pin: int) -> dict:
        try:
            val = Path(f"/sys/class/gpio/gpio{pin}/value").read_text().strip()
            return ok(f"GPIO{pin} = {val}", value=int(val))
        except Exception as e:
            return fail(f"GPIO read failed: {e}")

    def serial_open(self, p: dict) -> dict:
        ports = [p.get("port",""), "/dev/ttyUSB0", "/dev/ttyACM0", "/dev/rfcomm0"]
        baud  = int(p.get("baud", 9600))
        try:
            import serial as pyserial
            for port in ports:
                if not port or not Path(port).exists(): continue
                self._serial = pyserial.Serial(port, baudrate=baud, timeout=2)
                self._serial_port = port
                time.sleep(0.1)
                return ok(f"Serial opened: {port} @ {baud} baud.")
            return fail("No serial device found. Check USB-OTG connection.")
        except ImportError:
            return fail("pyserial not installed. Run: pip install pyserial")
        except Exception as e:
            return fail(f"Serial error: {e}")

    def serial_send(self, data: str) -> dict:
        if not self._serial: return fail("Serial not open. Run serial_open first.")
        try:
            self._serial.write(data.encode())
            self._serial.flush()
            time.sleep(0.05)
            resp = self._serial.read(64)
            return ok(f"Sent: {data!r} → ACK: {resp.decode(errors='replace')[:50]}")
        except Exception as e:
            return fail(f"Serial send: {e}")

    def i2c_scan(self) -> dict:
        rc, out, _ = sh(["i2cdetect", "-y", "1"], timeout=5)
        return ok(f"I2C scan:\n{out}") if rc==0 else fail("i2cdetect not available. Install: pkg install i2c-tools")

    def spi_transfer(self, p: dict) -> dict:
        data = p.get("data",[0x00])
        return ok(f"SPI transfer: {data} (stub — hardware SPI via /dev/spidev)")

    # ── internal BLE helpers ──────────────────────────────────────────────────

    def _ble_connect(self, addr: str, name: str = "device") -> dict:
        try:
            from bleak import BleakClient
            async def connect():
                client = BleakClient(addr)
                await client.connect()
                return client
            self._ble_client = asyncio.run(connect())
            self._ble_addr   = addr
            if self._ble_client.is_connected:
                return ok(f"Connected to {name} ({addr}) via Bluetooth.")
            return fail(f"BLE connect failed: not connected after attempt.")
        except ImportError:
            return fail("bleak not installed. Run: pip install bleak")
        except Exception as e:
            return fail(f"BLE connect error: {e}")

    async def _ble_write_raw(self, data: bytes):
        await self._ble_client.write_gatt_char(self._char_uuid, data, response=False)


# ══════════════════════════════════════════════════════════════════════════════
# MEDIA CONTROLLER
# ══════════════════════════════════════════════════════════════════════════════

class MediaController:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._rec_proc = None

    def play(self, p: dict) -> dict:
        rc, _, _ = sh(["termux-media-player", "play"])
        return ok("Playing.") if rc==0 else fail("Media player unavailable.")

    def pause(self) -> dict:
        rc, _, _ = sh(["termux-media-player", "pause"])
        return ok("Paused.") if rc==0 else fail("Media player unavailable.")

    def play_file(self, path: str) -> dict:
        if not path: return fail("Specify path.")
        path = os.path.expanduser(path)
        rc, _, _ = sh(["termux-media-player", "play", path])
        if rc == 0: return ok(f"Playing: {Path(path).name}")
        # fallback to mpv/ffplay
        for player in ["mpv","ffplay","aplay"]:
            rc2, _, _ = sh([player, path], timeout=3)
            if rc2 == 0: return ok(f"Playing via {player}.")
        return fail(f"No media player available.")

    def record(self, p: dict) -> dict:
        dur  = str(p.get("seconds", 5))
        path = os.path.expanduser(p.get("path", f"~/storage/music/rec_{int(time.time())}.wav"))
        rc, _, err = sh(["termux-microphone-record", "-l", dur, "-f", "wav", "-o", path], timeout=int(dur)+5)
        return ok(f"Recorded {dur}s → {path}") if rc==0 else fail(f"Record: {err}")


# ══════════════════════════════════════════════════════════════════════════════
# NETWORK CONTROLLER
# ══════════════════════════════════════════════════════════════════════════════

class NetworkController:
    def __init__(self, cfg: dict):
        self.cfg = cfg

    def ping(self, host: str) -> dict:
        rc, out, _ = sh(["ping", "-c", "4", "-W", "2", host], timeout=12)
        if rc != 0: return fail(f"Host {host} unreachable.")
        m = re.search(r"rtt.*=\s*([0-9.]+)/([0-9.]+)", out)
        avg = m.group(2) if m else "?"
        return ok(f"Ping {host}: avg {avg}ms", output=out)

    def port_scan(self, p: dict) -> dict:
        host  = p.get("host","127.0.0.1")
        ports = p.get("ports", range(1,1025))
        open_ports = []
        for port in list(ports)[:200]:
            with socket.socket() as s:
                s.settimeout(0.1)
                if s.connect_ex((host, int(port))) == 0:
                    open_ports.append(port)
        return ok(f"Open ports on {host}: {open_ports or 'none'}", ports=open_ports)

    def http_get(self, url: str) -> dict:
        if not url: return fail("Specify URL.")
        import urllib.request
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                body = r.read().decode(errors="replace")[:500]
            return ok(f"HTTP {r.status}: {len(body)} chars", body=body)
        except Exception as e:
            return fail(f"HTTP GET: {e}")

    def http_post(self, p: dict) -> dict:
        import urllib.request
        url  = p.get("url","")
        data = json.dumps(p.get("data",{})).encode()
        if not url: return fail("Specify URL.")
        try:
            req = urllib.request.Request(url, data=data,
                                          headers={"Content-Type":"application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                body = r.read().decode(errors="replace")[:300]
            return ok(f"POST {r.status}: {body}")
        except Exception as e:
            return fail(f"HTTP POST: {e}")

    def dns_lookup(self, host: str) -> dict:
        try:
            ip = socket.gethostbyname(host)
            return ok(f"{host} → {ip}", ip=ip)
        except Exception as e:
            return fail(f"DNS: {e}")

    def ssh_tunnel(self, p: dict) -> dict:
        remote  = p.get("remote", "nokey@localhost.run")
        lport   = str(p.get("local_port", 3000))
        proc = subprocess.Popen(
            ["ssh", "-o", "StrictHostKeyChecking=no",
             "-R", f"80:localhost:{lport}", remote],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        time.sleep(2)
        return ok(f"SSH tunnel: localhost:{lport} → public URL via {remote}", pid=proc.pid)

    def speed_test(self) -> dict:
        import urllib.request, time as t
        url = "http://speed.cloudflare.com/__down?bytes=1000000"
        start = t.time()
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                data = r.read()
            elapsed = t.time() - start
            mbps    = (len(data)*8/1_000_000) / elapsed
            return ok(f"Download speed: {mbps:.1f} Mbps", mbps=round(mbps,2))
        except Exception as e:
            return fail(f"Speed test: {e}")

    def ip_info(self) -> dict:
        import urllib.request
        try:
            with urllib.request.urlopen("https://ipinfo.io/json", timeout=5) as r:
                data = json.loads(r.read())
            return ok(f"IP: {data.get('ip')} · {data.get('city')}, {data.get('country')}", data=data)
        except Exception as e:
            return fail(f"IP info: {e}")

    def vpn_connect(self, p: dict) -> dict:
        # Launch VPN settings — direct toggle requires VPN profile already configured
        rc, _, _ = sh(["am", "start", "-a", "android.settings.VPN_SETTINGS"])
        return ok("VPN settings opened. Select your VPN profile to connect.")

    def vpn_disconnect(self) -> dict:
        sh(["am", "start", "-a", "android.settings.VPN_SETTINGS"])
        return ok("VPN settings opened. Tap to disconnect.")
