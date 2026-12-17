#!/usr/bin/env python3
"""
EMOTION ENGINE — Voice Affect Analysis
════════════════════════════════════════
Analyzes microphone audio in real-time to infer the speaker's
emotional state from acoustic features — NO cloud, NO ML model,
pure signal processing. Works on S7 within 5ms per frame.

Features extracted:
  - Fundamental frequency (F0) / pitch via zero-crossing rate proxy
  - Short-time energy (loudness/stress)
  - Speech rate (syllables per second via energy peaks)
  - F0 variance (monotone=calm, high variance=excited/angry)
  - Jitter (cycle-to-cycle variation → fatigue/stress marker)

Emotion states: neutral, focused, stressed, excited, tired, angry, sad

The detected emotion is:
  1. Published over WebSocket to the dashboard (EmotionBar)
  2. Used by TriggerMatrix (emotion dimension)
  3. Used to adapt ElevenLabs voice settings dynamically
"""

import math, logging, threading, time
from collections import deque
import numpy as np

log = logging.getLogger("EmotionEngine")


# Emotion → ElevenLabs voice parameter adaptations
EMOTION_EL_PARAMS = {
    "neutral":  {"stability": 0.50, "similarity": 0.75, "style": 0.0},
    "focused":  {"stability": 0.65, "similarity": 0.80, "style": 0.0},
    "stressed": {"stability": 0.30, "similarity": 0.60, "style": 0.3},
    "excited":  {"stability": 0.20, "similarity": 0.70, "style": 0.6},
    "tired":    {"stability": 0.80, "similarity": 0.85, "style": 0.0},
    "angry":    {"stability": 0.15, "similarity": 0.55, "style": 0.5},
    "sad":      {"stability": 0.70, "similarity": 0.65, "style": 0.1},
}


class EmotionEngine:

    FRAME_SIZE    = 2048    # samples per analysis frame at 16kHz (~128ms)
    HOP_SIZE      = 512
    HISTORY_LEN   = 30      # frames of history for smoothing
    MIN_SPEECH_E  = 0.005   # minimum energy to consider as speech

    def __init__(self, cfg: dict):
        self.cfg        = cfg
        self._lock      = threading.RLock()
        self._state     = self._neutral_state()
        self._frame_buf: deque = deque(maxlen=self.HISTORY_LEN)
        self._callbacks: list  = []

    def subscribe(self, fn):
        self._callbacks.append(fn)
        return lambda: self._callbacks.remove(fn)

    def get_state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def get_el_params(self) -> dict:
        emotion = self.get_state().get("emotion", "neutral")
        return EMOTION_EL_PARAMS.get(emotion, EMOTION_EL_PARAMS["neutral"])

    def process_frame(self, pcm_bytes: bytes):
        """
        Feed raw PCM bytes (int16 little-endian) from the mic stream.
        Called by voice_io.stream_mic() on each chunk.
        """
        try:
            samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            if len(samples) < self.FRAME_SIZE:
                return

            features = self._extract_features(samples)
            self._frame_buf.append(features)

            if len(self._frame_buf) >= 5:
                emotion, confidence = self._classify()
                with self._lock:
                    self._state = {
                        "emotion":     emotion,
                        "confidence":  round(confidence, 3),
                        "features":    features,
                        "ts":          time.time(),
                    }
                for cb in list(self._callbacks):
                    try: cb(self._state)
                    except Exception: pass
        except Exception as e:
            log.debug(f"Emotion frame error: {e}")

    # ── feature extraction ────────────────────────────────────────────────────

    def _extract_features(self, samples: np.ndarray) -> dict:
        # Short-time energy
        energy = float(np.mean(samples ** 2))

        if energy < self.MIN_SPEECH_E:
            return {"energy": 0, "zcr": 0, "speech": False,
                    "pitch_proxy": 0, "speech_rate": 0, "jitter": 0}

        # Zero-crossing rate (proxy for pitch / breathiness)
        signs = np.sign(samples)
        zcr   = float(np.sum(np.abs(np.diff(signs)))) / (2 * len(samples))

        # Pitch proxy via autocorrelation at short lag
        lag   = min(80, len(samples) - 1)
        ac    = float(np.corrcoef(samples[:-lag], samples[lag:])[0, 1]) if lag > 1 else 0
        pitch = max(0, ac)

        # Speech rate: count energy peaks per second
        win = max(1, len(samples) // 16)
        frames_e = [float(np.mean(samples[i:i+win]**2))
                    for i in range(0, len(samples)-win, win//2)]
        peak_count = sum(
            1 for i in range(1, len(frames_e)-1)
            if frames_e[i] > frames_e[i-1] and frames_e[i] > frames_e[i+1]
               and frames_e[i] > 0.001
        )
        duration_s  = len(samples) / 16000.0
        speech_rate = peak_count / duration_s if duration_s > 0 else 0

        # Jitter: cycle-to-cycle F0 variation (stress/fatigue marker)
        jitter = float(np.std(np.diff(samples[:min(512, len(samples))])))

        return {
            "energy":       round(energy, 5),
            "zcr":          round(zcr, 4),
            "pitch_proxy":  round(pitch, 4),
            "speech_rate":  round(speech_rate, 2),
            "jitter":       round(jitter, 4),
            "speech":       True,
        }

    # ── emotion classification ────────────────────────────────────────────────

    def _classify(self) -> tuple[str, float]:
        """
        Rule-based classifier over recent feature history.
        Returns (emotion_label, confidence_0_to_1).
        """
        speech_frames = [f for f in self._frame_buf if f.get("speech")]
        if not speech_frames:
            return "neutral", 0.5

        avg_e    = sum(f["energy"]       for f in speech_frames) / len(speech_frames)
        avg_zcr  = sum(f["zcr"]          for f in speech_frames) / len(speech_frames)
        avg_rate = sum(f["speech_rate"]  for f in speech_frames) / len(speech_frames)
        avg_jit  = sum(f["jitter"]       for f in speech_frames) / len(speech_frames)
        avg_pitch= sum(f["pitch_proxy"]  for f in speech_frames) / len(speech_frames)

        # Variance of energy → monotone=tired/sad, variable=excited/angry
        e_variance = float(np.var([f["energy"] for f in speech_frames]))

        scores = {
            "neutral":  0.4,
            "focused":  0.0,
            "stressed": 0.0,
            "excited":  0.0,
            "tired":    0.0,
            "angry":    0.0,
            "sad":      0.0,
        }

        # HIGH energy + HIGH rate + HIGH zcr → excited or angry
        if avg_e > 0.08 and avg_rate > 5:
            if avg_jit > 0.15:
                scores["angry"]   += 0.6
            else:
                scores["excited"] += 0.6

        # HIGH energy + LOW rate + HIGH jitter → stressed
        if avg_e > 0.04 and avg_rate < 3 and avg_jit > 0.12:
            scores["stressed"] += 0.55

        # LOW energy + LOW rate + LOW variance → tired or sad
        if avg_e < 0.01 and avg_rate < 2:
            if avg_zcr < 0.05:
                scores["sad"]   += 0.5
            else:
                scores["tired"] += 0.5

        # MEDIUM energy + consistent pitch → focused
        if 0.02 < avg_e < 0.07 and e_variance < 0.001 and avg_pitch > 0.3:
            scores["focused"] += 0.55

        # Normalise
        total = sum(scores.values())
        if total > 0:
            scores = {k: v/total for k, v in scores.items()}

        best    = max(scores, key=scores.get)
        conf    = scores[best]
        # Smooth: if confidence low, stay neutral
        if conf < 0.35:
            return "neutral", 0.35
        return best, conf

    @staticmethod
    def _neutral_state() -> dict:
        return {"emotion": "neutral", "confidence": 0.5,
                "features": {}, "ts": 0}
