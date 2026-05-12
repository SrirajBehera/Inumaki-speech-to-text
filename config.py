"""
config.py — All tunable constants in one place.
"""

import os
import pyaudio

# ── Audio ────────────────────────────────────────────────
CHUNK            = 512
FORMAT           = pyaudio.paInt16
CHANNELS         = 1
RATE             = 16000
MIN_RECORDING_SECONDS = 0.8

# ── Streaming engine ─────────────────────────────────────
STREAM_POLL_INTERVAL      = 0.4   # seconds between streaming passes
MIN_STREAM_AUDIO_SECONDS  = 0.5
STREAM_WINDOW_SECONDS     = 30   # grow up to 30s before rolling; keeps full sentence context

# ── Confidence gating ────────────────────
# Streaming: reject hypotheses with avg_log_prob below this
STREAM_LOG_PROB_THRESHOLD = -1.0
# Final pass: slightly more lenient
FINAL_LOG_PROB_THRESHOLD  = -1.2

# ── initial_prompt ────────────────────────
INITIAL_PROMPT_WORDS = 20   # last N words fed as Whisper context

# ── Backspace batching ────────────────────
# AppleScript repeat-loop batch size (chars per script call)
BACKSPACE_BATCH_SIZE = 50

# ── partial injection guard ───────────────
# (logic in CorrectionEngine, no tunable constant needed)

# ── Punctuation restoration ───────────────
PUNCTUATION_ENABLED = True

# ── Cross-session context memory ──────────
CONTEXT_MEMORY_PATH    = os.path.expanduser("~/.wispr_clone/context.json")
CONTEXT_MAX_WORDS      = 50      # words stored between sessions
CONTEXT_MAX_AGE_HOURS  = 2       # ignore context older than this

# ── UI overlay ────────────────────────────
OVERLAY_WIDTH         = 620
OVERLAY_HEIGHT        = 100
OVERLAY_BOTTOM_MARGIN = 80    # px from bottom of screen
OVERLAY_FONT_SIZE     = 17
OVERLAY_CORNER_RADIUS = 14.0
OVERLAY_ALPHA         = 0.88

# ── Whisper models ───────────────────────────────────────
WHISPER_MODEL_SIZE = "small.en"

# ── Hotkey ───────────────────────────────────────────────
HOTKEY_DEBOUNCE_SECONDS = 0.4

# ── Correction engine ────────────────────────────────────
MAX_BACKSPACE_CHARS = 300
