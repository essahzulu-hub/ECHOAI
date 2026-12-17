#!/usr/bin/env python3
"""
Voice I/O Module — ElevenLabs Edition
TTS chain: ElevenLabs (primary) → pyttsx3 → termux-tts-speak
STT: Vosk offline (unchanged)
"""

import os, sys, json, logging, queue, threading, subprocess, tempfile
from pathlib import Path

import numpy as np
import sounddevice as sd
import vosk

log = logging.getLogger("VoiceIO")

try:
    import pyttsx3
    _PYTTSX3 = True
except ImportError:
    _PYTTSX3 = False

# ── ElevenLabs ────────────────────────────────────────────────────────────────
try:
    from elevenlabs.client import ElevenLabs as _ELClient
    from elevenlabs.types import VoiceSettings as _VoiceSettings
    _EL_SDK = True
except ImportError:
    _EL_SDK = False
    log.warning("elevenlabs SDK not installed. Run: pip install elevenlabs")


class VoiceIO:
    def __init__(self, cfg: dict):
        self.cfg         = cfg
        self.sample_rate = cfg.get("sample_rate", 16000)
        self.chunk_size  = cfg.get("chunk_size",  8000)
        self.tts_rate    = cfg.get("tts_rate",    160)
        self.tts_vol     = cfg.get("tts_volume",  0.9)
        self.model_path  = cfg.get("vosk_model",
            str(Path.home() / "voicecontrol/models/vosk-model-small-en-us-0.15"))

        # ElevenLabs config
        self.el_api_key   = (cfg.get("elevenlabs_api_key")
                             or os.environ.get("ELEVENLABS_API_KEY", ""))
        self.el_voice_id  = cfg.get("elevenlabs_voice_id", "")   # set via dashboard
        self.el_model     = cfg.get("elevenlabs_model", "eleven_multilingual_v2")
        self.el_stability = cfg.get("el_stability", 0.5)
        self.el_similarity= cfg.get("el_similarity", 0.75)

        self._el_client   = None
        self._el_bad      = False   # set True on auth failure
        self._tts_engine  = None
        self._tts_lock    = threading.Lock()
        self._model       = None

        self._init_el()
        self._load_vosk()

    # ── ElevenLabs init ───────────────────────────────────────────────────────
    def _init_el(self):
        if not _EL_SDK:
            log.warning("EL SDK missing — falling back to pyttsx3/termux")
            return
        if not self.el_api_key:
            log.warning("No ELEVENLABS_API_KEY in config/.env — TTS will use fallback")
            return
        try:
            self._el_client = _ELClient(api_key=self.el_api_key)
            # Resolve default voice if not set
            if not self.el_voice_id:
                self.el_voice_id = self._pick_default_voice()
            log.info(f"ElevenLabs ready — voice_id={self.el_voice_id!r} "
                     f"model={self.el_model!r}")
        except Exception as e:
            log.error(f"ElevenLabs init failed: {e}")
            self._el_bad = True

    def _pick_default_voice(self) -> str:
        """Pick the first premade voice if no voice is configured."""
        try:
            voices = self._el_client.voices.get_all().voices
            # Prefer a well-known neutral voice
            preferred = ["Rachel", "Aria", "Josh", "Charlie", "Emily"]
            for p in preferred:
                for v in voices:
                    if v.name == p:
                        log.info(f"Auto-selected EL voice: {v.name} ({v.voice_id})")
                        return v.voice_id
            # Fallback to first
            if voices:
                log.info(f"Auto-selected EL voice: {voices[0].name}")
                return voices[0].voice_id
        except Exception as e:
            log.warning(f"Voice list fetch failed: {e}")
        return ""

    def update_voice(self, voice_id: str, model: str = None):
        """Hot-swap voice without restarting (called from dashboard)."""
        self.el_voice_id = voice_id
        if model:
            self.el_model = model
        log.info(f"Voice updated → {voice_id!r} / {self.el_model!r}")

    # ── Vosk ──────────────────────────────────────────────────────────────────
    def _load_vosk(self):
        if not Path(self.model_path).exists():
            log.error(f"Vosk model not found: {self.model_path}")
            log.error("Run setup.sh to download the model")
            sys.exit(1)
        vosk.SetLogLevel(-1)
        self._model = vosk.Model(self.model_path)
        log.info("Vosk model loaded")

    def make_recognizer(self) -> vosk.KaldiRecognizer:
        rec = vosk.KaldiRecognizer(self._model, self.sample_rate)
        rec.SetWords(True)
        rec.SetPartialWords(True)
        return rec

    # ── Mic streaming ─────────────────────────────────────────────────────────
    def stream_mic(self, audio_queue: queue.Queue):
        def callback(indata, frames, time_info, status):
            if status:
                log.debug(f"Mic status: {status}")
            pcm = (indata[:, 0] * 32767).astype(np.int16)
            try:
                audio_queue.put_nowait(bytes(pcm))
            except queue.Full:
                pass

        log.info(f"Mic stream @ {self.sample_rate}Hz")
        try:
            with sd.InputStream(
                samplerate=self.sample_rate, channels=1,
                dtype="float32", blocksize=self.chunk_size,
                device=self._find_mic(), callback=callback,
            ):
                import time
                while True:
                    time.sleep(0.1)
        except Exception as e:
            log.error(f"Mic error: {e}")

    def _find_mic(self):
        try:
            for i, d in enumerate(sd.query_devices()):
                if d["max_input_channels"] > 0:
                    n = d["name"].lower()
                    if any(k in n for k in ("built", "primary", "default", "android")):
                        return i
            return sd.default.device[0]
        except Exception:
            return None

    # ── TTS ───────────────────────────────────────────────────────────────────
    def speak(self, text: str, blocking: bool = True):
        if not text:
            return
        log.info(f"TTS → {text!r}")
        fn = self._tts
        if blocking:
            fn(text)
        else:
            threading.Thread(target=fn, args=(text,), daemon=True).start()

    def _tts(self, text: str):
        with self._tts_lock:
            # 1. ElevenLabs (highest quality)
            if self._try_elevenlabs(text):
                return
            # 2. pyttsx3 (offline fallback)
            if _PYTTSX3 and self._try_pyttsx3(text):
                return
            # 3. Termux TTS (last resort)
            self._try_termux_tts(text)

    def _try_elevenlabs(self, text: str) -> bool:
        if self._el_bad or not self._el_client or not self.el_voice_id:
            return False
        try:
            voice_settings = _VoiceSettings(
                stability=self.el_stability,
                similarity_boost=self.el_similarity,
                style=0.0,
                use_speaker_boost=True,
            )

            # Streaming generation → collect bytes → write temp file → play
            audio_gen = self._el_client.text_to_speech.convert(
                voice_id=self.el_voice_id,
                text=text,
                model_id=self.el_model,
                voice_settings=voice_settings,
                output_format="mp3_44100_128",
            )

            # Collect all chunks
            audio_bytes = b"".join(audio_gen)
            if len(audio_bytes) < 100:
                log.warning("EL returned empty audio")
                return False

            # Play via termux-media-player (available on Android)
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                f.write(audio_bytes)
                tmp_path = f.name

            rc = subprocess.run(
                ["termux-media-player", "play", tmp_path],
                capture_output=True, timeout=60
            ).returncode

            # Cleanup temp file after playback
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

            if rc == 0:
                log.info(f"EL TTS OK ({len(audio_bytes)}B) via termux-media-player")
                return True

            # Fallback: mpv or ffplay
            for player in ["mpv", "ffplay", "aplay"]:
                with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                    f.write(audio_bytes)
                    tmp_path = f.name
                rc2 = subprocess.run(
                    [player, "-nodisp", "-autoexit", tmp_path]
                    if player == "ffplay"
                    else [player, tmp_path],
                    capture_output=True, timeout=60
                ).returncode
                try:
                    os.unlink(tmp_path)
                except Exception:
                    pass
                if rc2 == 0:
                    log.info(f"EL TTS OK via {player}")
                    return True

            return False

        except Exception as e:
            err_str = str(e)
            if "401" in err_str or "unauthorized" in err_str.lower() or "invalid_api_key" in err_str.lower():
                log.error("ElevenLabs API key invalid — disabling EL TTS")
                self._el_bad = True
            elif "quota" in err_str.lower() or "429" in err_str:
                log.warning("ElevenLabs quota exceeded")
            else:
                log.warning(f"ElevenLabs TTS error: {err_str[:100]}")
            return False

    def _try_pyttsx3(self, text: str) -> bool:
        try:
            if self._tts_engine is None:
                self._tts_engine = pyttsx3.init()
                self._tts_engine.setProperty("rate",   self.tts_rate)
                self._tts_engine.setProperty("volume", self.tts_vol)
                voices = self._tts_engine.getProperty("voices")
                for v in voices:
                    if "female" in v.name.lower() or "en-us" in v.id.lower():
                        self._tts_engine.setProperty("voice", v.id)
                        break
            self._tts_engine.say(text)
            self._tts_engine.runAndWait()
            return True
        except Exception as e:
            log.warning(f"pyttsx3 error: {e}")
            self._tts_engine = None
            return False

    def _try_termux_tts(self, text: str):
        try:
            subprocess.run(
                ["termux-tts-speak", text.replace("'","\'")],
                timeout=30, check=True, capture_output=True
            )
        except Exception as e:
            log.warning(f"Termux TTS error: {e}")

    # ── Noise calibration ─────────────────────────────────────────────────────
    def calibrate_noise(self, seconds: float = 2.0) -> float:
        try:
            rec = sd.rec(int(seconds * self.sample_rate),
                         samplerate=self.sample_rate, channels=1, dtype="float32")
            sd.wait()
            return float(np.sqrt(np.mean(rec ** 2)))
        except Exception:
            return 0.02
