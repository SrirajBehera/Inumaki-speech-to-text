"""
correction_engine.py — live correction.

_finalized flag prevents stale partials from
injecting after the final transcription has already run.

final_only mode — partials update the overlay / sentence
buffer but are NOT injected into the active app. Only the
final transcription is injected. Toggle via --final-only CLI flag.
"""

import logging
from threading import Lock
from typing import Callable

from config import MAX_BACKSPACE_CHARS

logger = logging.getLogger(__name__)


# ── Word-level diff helpers ──────────────────────────────

def _common_prefix_len(a: list[str], b: list[str]) -> int:
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    return i


# ── Sentence buffer ──────────────────────────────────────

class SentenceBuffer:
    """Mutable word-level buffer tracking current hypothesis."""

    def __init__(self):
        self._words: list[str] = []
        self._lock = Lock()

    def reset(self):
        with self._lock:
            self._words = []

    def update(self, new_text: str) -> tuple[str, str]:
        """
        Diff new_text vs current buffer.
        Returns (backspace_over, append_text).
        """
        new_words = new_text.strip().split()

        with self._lock:
            old_words = list(self._words)

        prefix_len  = _common_prefix_len(old_words, new_words)
        stale_words = old_words[prefix_len:]
        new_tail    = new_words[prefix_len:]

        stale_str  = " ".join(stale_words)
        append_str = " ".join(new_tail)

        # Include the joining space between prefix and stale suffix
        backspace_over = (" " + stale_str) if (stale_words and old_words[:prefix_len]) else stale_str

        with self._lock:
            self._words = new_words

        return backspace_over, append_str

    @property
    def text(self) -> str:
        with self._lock:
            return " ".join(self._words)

    @property
    def word_count(self) -> int:
        with self._lock:
            return len(self._words)


# ── Correction engine ────────────────────────────────────

class CorrectionEngine:
    """
    Wires the sentence buffer to inject_fn / backspace_fn.

    final_only=True  → on_partial() skips injection (CLI flag mode)
    overlay          → optional TranscriptOverlay updated on every hypothesis
    """

    def __init__(
        self,
        inject_fn: Callable[[str], None],
        backspace_fn: Callable[[int], None],
        final_only: bool = False,
        overlay=None,
    ):
        self._inject    = inject_fn
        self._backspace = backspace_fn
        self._final_only = final_only
        self._overlay   = overlay

        self._buffer    = SentenceBuffer()
        self._lock      = Lock()
        self._injected_chars: int = 0

        # guard flag
        self._finalized: bool = False

    # ── Lifecycle ────────────────────────────────────────

    def reset(self):
        with self._lock:
            self._injected_chars = 0
            self._finalized      = False
        self._buffer.reset()
        if self._overlay:
            self._overlay.update("")
        logger.info("[CorrectionEngine] reset")

    # ── Partial (streaming) ──────────────────────────────

    def on_partial(self, partial_text: str):
        """
        Called by StreamingEngine with each new hypothesis.
        no-op if already finalized.
        """
        if not partial_text:
            return

        # guard
        with self._lock:
            if self._finalized:
                logger.info("[CorrectionEngine] partial ignored — finalized")
                return

        # Always update overlay regardless of final_only
        if self._overlay:
            self._overlay.update(f"🎙 {partial_text}")

        if self._final_only:
            # In final-only mode, still track the buffer for context
            # but don't touch the active app
            self._buffer.update(partial_text)
            logger.info(f"[CorrectionEngine] partial (no-inject): '{partial_text}'")
            return

        logger.info(f"[CorrectionEngine] partial → '{partial_text}'")
        self._apply_diff(partial_text)

    # ── Final ────────────────────────────────────────────

    def on_final(self, final_text: str):
        """Called when the high-quality final model finishes."""
        if not final_text:
            return

        logger.info(f"[CorrectionEngine] final → '{final_text}'")

        # mark as finalized so no more partials inject
        with self._lock:
            self._finalized = True

        # Update overlay with final text
        if self._overlay:
            self._overlay.update(f"✅ {final_text}")

        if self._final_only:
            # In final-only mode: erase ALL partial text we tracked
            # (none was injected, so just inject the full final text)
            self._buffer.reset()
            with self._lock:
                self._injected_chars = 0
            self._inject(final_text + " ")
            return

        self._apply_diff(final_text, trailing_space=True)

    # ── Internal ─────────────────────────────────────────

    def _apply_diff(self, new_text: str, trailing_space: bool = False):
        backspace_over, append_text = self._buffer.update(new_text)

        with self._lock:
            n_back = min(len(backspace_over), MAX_BACKSPACE_CHARS)

            if n_back > 0:
                logger.info(f"[CorrectionEngine] backspace ×{n_back}")
                self._backspace(n_back)
                self._injected_chars = max(0, self._injected_chars - n_back)

            if append_text:
                inject_str = (
                    append_text if self._injected_chars == 0
                    else " " + append_text
                )
                self._inject(inject_str)
                self._injected_chars += len(inject_str)

            if trailing_space:
                self._inject(" ")
                self._injected_chars += 1
