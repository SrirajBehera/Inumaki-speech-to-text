"""
context_memory.py — Improvement 6: Cross-session context storage.

Persists the last N words typed to disk so Whisper can use them
as initial_prompt on the next launch (improves continuity).
Context older than CONTEXT_MAX_AGE_HOURS is discarded.
"""

import json
import logging
import os
import time

from config import (
    CONTEXT_MEMORY_PATH,
    CONTEXT_MAX_WORDS,
    CONTEXT_MAX_AGE_HOURS,
    INITIAL_PROMPT_WORDS,
)

logger = logging.getLogger(__name__)


class ContextMemory:
    """
    Manages a rolling window of the last typed words.

    in-session  → append() after each final transcription
    cross-session → loaded from disk on __init__, saved on update
    """

    def __init__(self):
        self._words: list[str] = []
        self._load()

    # ── Public API ──────────────────────────────────────

    def append(self, text: str):
        """Add final transcription text to the context window."""
        new_words = text.strip().split()
        self._words.extend(new_words)
        # Keep only the tail
        self._words = self._words[-CONTEXT_MAX_WORDS:]
        self._save()
        logger.debug(f"[ContextMemory] window={len(self._words)} words")

    def get_prompt(self, n: int = INITIAL_PROMPT_WORDS) -> str:
        """Return the last n words as a string for Whisper initial_prompt."""
        
        # Load custom domain vocabulary (Phase 12)
        vocab_str = ""
        try:
            if os.path.exists("vocab.txt"):
                with open("vocab.txt", "r") as f:
                    vocab_words = [line.strip() for line in f if line.strip()]
                    vocab_str = ", ".join(vocab_words) + ". "
        except Exception as e:
            logger.warning(f"[ContextMemory] vocab load failed: {e}")

        tail = self._words[-n:] if self._words else []
        context_str = " ".join(tail)
        
        return (vocab_str + context_str).strip()

    def clear(self):
        self._words = []
        self._save()

    # ── Persistence ─────────────────────────────────────

    def _save(self):
        try:
            os.makedirs(os.path.dirname(CONTEXT_MEMORY_PATH), exist_ok=True)
            with open(CONTEXT_MEMORY_PATH, "w") as f:
                json.dump({"words": self._words, "ts": time.time()}, f)
        except Exception as e:
            logger.warning(f"[ContextMemory] save failed: {e}")

    def _load(self):
        try:
            if not os.path.exists(CONTEXT_MEMORY_PATH):
                return
            with open(CONTEXT_MEMORY_PATH) as f:
                data = json.load(f)
            age_hours = (time.time() - data.get("ts", 0)) / 3600
            if age_hours > CONTEXT_MAX_AGE_HOURS:
                logger.info("[ContextMemory] stale context discarded")
                return
            self._words = data.get("words", [])[-CONTEXT_MAX_WORDS:]
            logger.info(
                f"[ContextMemory] loaded {len(self._words)} words "
                f"({age_hours:.1f}h old)"
            )
        except Exception as e:
            logger.warning(f"[ContextMemory] load failed: {e}")
