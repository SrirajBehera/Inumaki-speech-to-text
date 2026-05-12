"""
correction_engine.py — Phase 3 Reconciliation Suffix Matcher.

This version implements a 'Stability Window'. 
Only the last 200 characters are considered 'active' and can be corrected.
Everything before that is 'committed' and frozen. 
This prevents runaway backspacing (O(N)) and ensures the UI stays stable.
"""

import logging
import re
from threading import Lock
from typing import Callable

logger = logging.getLogger(__name__)

# Max distance back the engine will look to perform a live correction.
# Prevents erasing the whole document if Whisper changes its mind about the start.
STABILITY_THRESHOLD_CHARS = 200 

def _words(text: str) -> list[str]:
    # Split by spaces but preserve newlines as distinct tokens
    return re.findall(r'\S+|\n', text.strip()) if text.strip() else []

def _join_words(words: list[str]) -> str:
    res = ""
    for i, w in enumerate(words):
        if i > 0 and w != "\n" and words[i-1] != "\n":
            res += " "
        res += w
    return res

def _common_prefix_len(a: list[str], b: list[str]) -> int:
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    return i

class CorrectionEngine:
    def __init__(self, inject_fn, backspace_fn, final_only=False, overlay=None):
        self._inject = inject_fn
        self._backspace = backspace_fn
        self._final_only = final_only
        self._overlay = overlay
        self._lock = Lock()

        # What is actually typed in the app
        self._on_screen_partial = ""
        self._on_screen_len = 0
        
        # 2-Pass Consensus state
        self._prev_hypothesis = ""
        
        self._finalized = False

    def reset(self):
        with self._lock:
            self._on_screen_partial = ""
            self._on_screen_len = 0
            self._prev_hypothesis = ""
            self._finalized = False
        if self._overlay: self._overlay.update("")
        logger.info("[CorrectionEngine] reset")

    def _reconcile_and_inject(self, target_words: list[str]):
        """Helper to diff on_screen text with target words and inject the difference."""
        on_screen_words = _words(self._on_screen_partial)
        prefix_idx = _common_prefix_len(on_screen_words, target_words)
        
        stale_words = on_screen_words[prefix_idx:]
        new_tail_words = target_words[prefix_idx:]

        if not stale_words and not new_tail_words:
            return # No change

        stale_str = _join_words(stale_words)
        if stale_words and prefix_idx > 0 and stale_words[0] != "\n" and on_screen_words[prefix_idx-1] != "\n":
            stale_str = " " + stale_str
        
        n_back = len(stale_str)
        n_back = min(n_back, self._on_screen_len, STABILITY_THRESHOLD_CHARS)

        if n_back > 0:
            self._backspace(n_back)
            self._on_screen_len -= n_back

        if new_tail_words:
            inject_str = _join_words(new_tail_words)
            if self._on_screen_len > 0 and inject_str and inject_str[0] != "\n" and on_screen_words and on_screen_words[prefix_idx-1] != "\n":
                inject_str = " " + inject_str
            
            self._inject(inject_str)
            self._on_screen_len += len(inject_str)

        self._on_screen_partial = _join_words(target_words)

    def on_partial(self, partial_text: str):
        if not partial_text: return
        
        with self._lock:
            if self._finalized: return

        if self._overlay:
            self._overlay.update(f"🎙 {partial_text}")
        
        if self._final_only:
            with self._lock: 
                self._on_screen_partial = partial_text
                self._prev_hypothesis = partial_text
            return

        # PHASE 11: Semantic Editing
        text_clean = re.sub(r'[^\w\s]', '', partial_text.lower().strip())
        if text_clean.endswith("scratch that") or text_clean.endswith("undo that"):
            logger.info(f"[SemanticEditing] Executing undo command on: {partial_text}")
            with self._lock:
                if self._on_screen_len > 0:
                    self._backspace(self._on_screen_len)
                    self._on_screen_len = 0
                self._on_screen_partial = ""
                self._prev_hypothesis = ""
            
            if hasattr(self, 'on_clear_audio') and self.on_clear_audio:
                self.on_clear_audio()
                
            if self._overlay:
                self._overlay.update("↩️ Undone")
            return

        with self._lock:
            new_hyp_words = _words(partial_text)
            prev_hyp_words = _words(self._prev_hypothesis)
            
            # PHASE 5: 2-Pass Consensus (Token Stability)
            # Only inject words that match the previous pass exactly
            stable_len = _common_prefix_len(prev_hyp_words, new_hyp_words)
            stable_words = new_hyp_words[:stable_len]
            
            self._reconcile_and_inject(stable_words)
            self._prev_hypothesis = partial_text

    def flush(self):
        """PHASE 4: Smart Endpointing. Flushes the unstable tail when speech pauses."""
        with self._lock:
            if self._finalized or not self._prev_hypothesis: return
            if self._final_only: return
            
            target_words = _words(self._prev_hypothesis)
            self._reconcile_and_inject(target_words)
            logger.info("[CorrectionEngine] flushed unstable tail")

    def commit_window(self):
        """Freeze the current text. Called by StreamingEngine when rolling."""
        with self._lock:
            logger.info(f"[CorrectionEngine] committing {self._on_screen_len} chars")
            self._on_screen_len = 0
            self._on_screen_partial = ""
            self._prev_hypothesis = ""

    def on_final(self, final_text: str):
        if not final_text: return
        with self._lock: self._finalized = True

        if self._overlay: self._overlay.update(f"✅ {final_text}")

        with self._lock:
            if self._on_screen_len > 0:
                self._backspace(self._on_screen_len)
                self._on_screen_len = 0
            
            self._inject(final_text + " ")
        logger.info("[CorrectionEngine] final done")
