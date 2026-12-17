#!/usr/bin/env python3
"""
GHOST ENGINE — Behavioral Prediction System
════════════════════════════════════════════
The Ghost Engine silently watches every action you take and builds a
probabilistic model of YOUR behavior. It then predicts your next action
BEFORE you ask for it.

Core algorithms (S7-optimised, zero neural network inference overhead):
  1. N-gram Markov chain on action sequences
  2. Temporal pattern matching (same-time-yesterday, weekly cycles)
  3. Context-weighted probability fusion
  4. Confidence-threshold gated execution

Autonomy Levels:
  0 = Manual     — purely reactive, no predictions
  1 = Suggest    — speaks prediction, waits for confirm
  2 = Soft Auto  — executes after 5s countdown (cancellable by voice)
  3 = Hard Auto  — executes immediately, speaks what it did
  4 = PHANTOM    — fully autonomous, adapts, evolves, runs your life
"""

import json, math, time, logging, threading
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict, deque
from typing import Optional

log = logging.getLogger("GhostEngine")


class GhostEngine:
    """Behavioral prediction engine with tiered autonomy execution."""

    # ── constants ─────────────────────────────────────────────────────────────
    MAX_HISTORY    = 5000       # action history entries to keep
    NGRAM_N        = 3          # trigram context window
    MIN_CONFIDENCE = 0.42       # minimum confidence to surface a prediction
    TIME_BUCKET_M  = 15         # 15-minute temporal buckets
    MAX_PREDICTIONS= 5          # how many alternatives to compute

    def __init__(self, cfg: dict, root: Path):
        self.cfg         = cfg
        self.root        = root
        self.data_path   = root / "models" / "behavioral" / "ghost_data.json"
        self.autonomy    = cfg.get("autonomy_level", 1)   # 0-4
        self._lock       = threading.RLock()

        # Core data structures
        self._history:     list  = []          # [{ts, action, params, context}]
        self._ngram_counts: dict = defaultdict(lambda: defaultdict(int))
        self._temporal:    dict  = {}           # {bucket_key: {action: count}}
        self._corrections: list  = []           # user said "no" → learn from it
        self._last_predict: dict  = {}
        self._on_predict_cb      = None         # callback(prediction_dict)

        self._load()
        self._rebuild_indices()
        log.info(f"Ghost engine ready — {len(self._history)} events, "
                 f"autonomy={self.autonomy}")

    # ── public API ────────────────────────────────────────────────────────────

    def observe(self, action: str, params: dict, context: dict):
        """Record a completed action. Call after every executor.execute()."""
        entry = {
            "ts":      datetime.utcnow().isoformat(),
            "action":  action,
            "params":  params,
            "context": context,          # battery, wifi, hour, dow, etc.
            "epoch":   time.time(),
        }
        with self._lock:
            self._history.append(entry)
            if len(self._history) > self.MAX_HISTORY:
                self._history = self._history[-self.MAX_HISTORY:]
            self._update_ngram(action)
            self._update_temporal(action, entry["ts"])
        self._save()

    def correct(self, predicted_action: str, actual_action: str):
        """
        User rejected prediction or gave a different command.
        Reduces the transition weight for (context → predicted).
        """
        with self._lock:
            self._corrections.append({
                "ts":        datetime.utcnow().isoformat(),
                "predicted": predicted_action,
                "actual":    actual_action,
            })
            # Penalise the wrong transition
            ctx = self._get_current_context_key()
            if predicted_action in self._ngram_counts[ctx]:
                self._ngram_counts[ctx][predicted_action] = max(
                    0, self._ngram_counts[ctx][predicted_action] - 3
                )
        self._save()
        log.info(f"Ghost correction: {predicted_action!r} → {actual_action!r}")

    def predict(self, context: dict) -> list[dict]:
        """
        Return up to MAX_PREDICTIONS candidate actions with confidence scores.
        Fuses Markov + temporal signals.
        """
        with self._lock:
            markov  = self._predict_markov()
            temporal = self._predict_temporal()

        # Fuse scores (weighted sum)
        fused: dict[str, float] = defaultdict(float)
        for action, score in markov.items():
            fused[action] += score * 0.65
        for action, score in temporal.items():
            fused[action] += score * 0.35

        # Sort and filter
        results = sorted(fused.items(), key=lambda x: x[1], reverse=True)
        predictions = []
        for action, confidence in results[:self.MAX_PREDICTIONS]:
            if confidence < self.MIN_CONFIDENCE:
                break
            predictions.append({
                "action":     action,
                "confidence": round(confidence, 3),
                "sources": {
                    "markov":   round(markov.get(action, 0), 3),
                    "temporal": round(temporal.get(action, 0), 3),
                },
            })

        if predictions:
            self._last_predict = predictions[0]
            log.debug(f"Ghost predicts: {predictions[0]['action']!r} "
                      f"({predictions[0]['confidence']:.2f})")

        return predictions

    def should_auto_execute(self, confidence: float) -> bool:
        """Return True if autonomy level + confidence justifies auto-execution."""
        thresholds = {0: 999, 1: 999, 2: 0.72, 3: 0.55, 4: 0.42}
        return confidence >= thresholds.get(self.autonomy, 999)

    def set_autonomy(self, level: int):
        level = max(0, min(4, level))
        self.autonomy = level
        log.info(f"Autonomy level set to {level}")

    def get_stats(self) -> dict:
        """Return stats for the dashboard."""
        with self._lock:
            total_actions = len(self._history)
            unique_actions = len(set(e["action"] for e in self._history))
            ngram_keys     = len(self._ngram_counts)
            temporal_keys  = len(self._temporal)
            last_24h = sum(
                1 for e in self._history
                if (time.time() - e.get("epoch", 0)) < 86400
            )
        return {
            "total_actions":   total_actions,
            "unique_actions":  unique_actions,
            "ngram_keys":      ngram_keys,
            "temporal_keys":   temporal_keys,
            "last_24h":        last_24h,
            "autonomy":        self.autonomy,
            "corrections":     len(self._corrections),
            "last_prediction": self._last_predict,
        }

    def get_insights(self) -> list[dict]:
        """Surface interesting behavioral patterns to the user."""
        insights = []
        with self._lock:
            # Most frequent actions
            freq: dict[str, int] = defaultdict(int)
            for e in self._history[-500:]:
                freq[e["action"]] += 1
            if freq:
                top = max(freq, key=freq.get)
                insights.append({
                    "type":    "habit",
                    "message": f"You use '{top}' most often ({freq[top]} times recently)",
                    "action":  top,
                })

            # Time-of-day patterns
            hour_actions: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
            for e in self._history[-1000:]:
                try:
                    h = datetime.fromisoformat(e["ts"]).hour
                    hour_actions[h][e["action"]] += 1
                except Exception:
                    pass
            for h, actions in hour_actions.items():
                if actions:
                    top_a = max(actions, key=actions.get)
                    if actions[top_a] >= 5:
                        t = f"{'morning' if h < 12 else 'afternoon' if h < 17 else 'evening'}"
                        insights.append({
                            "type":    "temporal",
                            "message": f"Every {t} around {h:02d}:xx you tend to '{top_a}'",
                            "action":  top_a,
                            "hour":    h,
                        })

            # Sequence patterns
            for i in range(len(self._history) - 2):
                a = self._history[i]["action"]
                b = self._history[i+1]["action"]
                c = self._history[i+2]["action"]
                if a and b and c and a != b:
                    key = f"{a}→{b}→{c}"
                    freq_seq = sum(
                        1 for j in range(len(self._history)-2)
                        if (self._history[j]["action"] == a and
                            self._history[j+1]["action"] == b and
                            self._history[j+2]["action"] == c)
                    )
                    if freq_seq >= 4:
                        insights.append({
                            "type":    "sequence",
                            "message": f"Pattern detected: you often do '{a}' → '{b}' → '{c}'",
                            "sequence": [a, b, c],
                            "count":   freq_seq,
                        })
                        break   # one sequence insight per call

        return insights[:6]

    def get_recent_timeline(self, n: int = 50) -> list[dict]:
        with self._lock:
            return list(reversed(self._history[-n:]))

    # ── internal ──────────────────────────────────────────────────────────────

    def _get_recent_actions(self, n: int = NGRAM_N - 1) -> tuple:
        return tuple(e["action"] for e in self._history[-(n):])

    def _get_current_context_key(self) -> str:
        recent = self._get_recent_actions(self.NGRAM_N - 1)
        return "→".join(recent) if recent else "__start__"

    def _update_ngram(self, action: str):
        ctx = self._get_current_context_key()
        self._ngram_counts[ctx][action] += 1

    def _update_temporal(self, action: str, ts_str: str):
        try:
            dt = datetime.fromisoformat(ts_str)
            bucket = self._temporal_key(dt)
            if bucket not in self._temporal:
                self._temporal[bucket] = defaultdict(int)
            self._temporal[bucket][action] += 1
        except Exception:
            pass

    def _temporal_key(self, dt: datetime) -> str:
        """15-min bucket key: dow_hhmm (e.g. '1_0815')"""
        m_bucket = (dt.minute // self.TIME_BUCKET_M) * self.TIME_BUCKET_M
        return f"{dt.weekday()}_{dt.hour:02d}{m_bucket:02d}"

    def _predict_markov(self) -> dict[str, float]:
        ctx = self._get_current_context_key()
        counts = self._ngram_counts.get(ctx, {})
        if not counts:
            # Back off to unigram
            ctx2 = self._get_recent_actions(1)
            if ctx2:
                counts = self._ngram_counts.get(ctx2[0], {})
        total = sum(counts.values())
        if total == 0:
            return {}
        return {a: c / total for a, c in counts.items()}

    def _predict_temporal(self) -> dict[str, float]:
        now    = datetime.utcnow()
        bucket = self._temporal_key(now)
        counts = self._temporal.get(bucket, {})
        total  = sum(counts.values())
        if total == 0:
            # Widen window: ±1 bucket
            alt_buckets = []
            for delta in [-self.TIME_BUCKET_M, self.TIME_BUCKET_M]:
                dt2 = now + timedelta(minutes=delta)
                alt_buckets.append(self._temporal_key(dt2))
            merged: dict[str, int] = defaultdict(int)
            for b in alt_buckets:
                for a, c in self._temporal.get(b, {}).items():
                    merged[a] += c
            total = sum(merged.values())
            counts = merged
        if total == 0:
            return {}
        return {a: c / total for a, c in counts.items()}

    def _rebuild_indices(self):
        """Rebuild ngram and temporal indices from raw history on load."""
        self._ngram_counts.clear()
        self._temporal.clear()
        for i, entry in enumerate(self._history):
            # Temporarily truncate history to simulate building up
            self._history = self._history[:i]
            self._update_ngram(entry["action"])
            self._update_temporal(entry["action"], entry["ts"])
        self._history = self._history   # restore — already mutated above

    def _save(self):
        try:
            self.data_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "history":      self._history[-self.MAX_HISTORY:],
                "corrections":  self._corrections[-500:],
                "autonomy":     self.autonomy,
                "temporal":     {k: dict(v) for k, v in self._temporal.items()},
            }
            self.data_path.write_text(json.dumps(payload))
        except Exception as e:
            log.warning(f"Ghost save failed: {e}")

    def _load(self):
        try:
            if not self.data_path.exists():
                return
            d = json.loads(self.data_path.read_text())
            self._history    = d.get("history", [])
            self._corrections= d.get("corrections", [])
            self.autonomy    = d.get("autonomy", self.autonomy)
            raw_temporal     = d.get("temporal", {})
            self._temporal   = {k: defaultdict(int, v) for k, v in raw_temporal.items()}
            log.info(f"Ghost loaded — {len(self._history)} events")
        except Exception as e:
            log.warning(f"Ghost load failed: {e}")
