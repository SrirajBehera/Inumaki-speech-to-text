"""
streaming_engine.py — Rolling partial-transcription loop.

Confidence gating: skip partials with low avg_log_prob
initial_prompt: fed from context_memory.get_prompt()
Overlay updated even when final_only (preview mode)
"""

import logging
import os
import tempfile
import threading
import time

import numpy as np
import soundfile as sf

from audio_processing import process_audio
from config import (
    RATE,
    STREAM_POLL_INTERVAL,
    STREAM_WINDOW_SECONDS,
    MIN_STREAM_AUDIO_SECONDS,
    STREAM_LOG_PROB_THRESHOLD,
)
from vad import SileroVAD
import formatting

logger = logging.getLogger(__name__)


class StreamingEngine:
    """
    Drives the live partial-transcription loop.

    get_context_fn() → str   returns current initial_prompt string
    """

    def __init__(
        self,
        recorder,
        transcriber,
        correction_engine,
        transcription_lock: threading.Lock,
        vad: SileroVAD,
        get_context_fn=None,
    ):
        self._recorder    = recorder
        self._transcriber = transcriber
        self._correction  = correction_engine
        self._lock        = transcription_lock
        self._vad         = vad
        self._get_context = get_context_fn or (lambda: "")

        self._active      = False
        self._thread      = None
        self._was_rolling = False
        
        # Phase 11: Hook up semantic editing callback
        self._correction.on_clear_audio = self._recorder.clear

    def start(self):
        self._active = True
        self._thread = threading.Thread(
            target=self._loop, daemon=True, name="StreamingEngine"
        )
        self._thread.start()
        logger.info("[StreamingEngine] started")

    def stop(self):
        self._active = False
        if self._thread and self._thread.is_alive():
            self._thread.join()
        logger.info("[StreamingEngine] stopped")

    # ── Main loop ────────────────────────────────────────

    def _loop(self):
        while self._active:
            try:
                time.sleep(STREAM_POLL_INTERVAL)
                if not self._active:
                    break
                if self._recorder.duration < MIN_STREAM_AUDIO_SECONDS:
                    continue
                self._process_window()
            except Exception as e:
                logger.exception(e)
        logger.info("[StreamingEngine] loop exited")

    def _process_window(self):
        audio_np = self._recorder.snapshot()
        if audio_np.size == 0:
            return

        window_samples = int(RATE * STREAM_WINDOW_SECONDS)
        full_samples   = audio_np.size

        # Detect if window rolled (audio longer than the window cap)
        window_rolled = full_samples > window_samples
        audio_np      = audio_np[-window_samples:]

        if len(audio_np) / RATE < MIN_STREAM_AUDIO_SECONDS:
            return

        # If the window rolls (30s max), we force an endpoint to prevent truncation bugs.
        if window_rolled:
            logger.info("[StreamingEngine] Window rolled. Forcing endpoint.")
            self._correction.flush()
            self._correction.commit_window()
            if not self._correction._final_only:
                self._recorder.clear()
            return

        logger.info(
            f"[StreamingEngine] window {len(audio_np)/RATE:.2f}s"
        )

        processed = process_audio(audio_np, RATE)
        speech, trailing_silence_ms = self._vad.filter_speech(processed, RATE)

        # PHASE 4: Smart Endpointing
        # If there is a pause in speech (>600ms) or no speech at all,
        # we consider the phrase finished. Flush, commit, and clear buffer.
        if not self._correction._final_only:
            if speech is None or trailing_silence_ms > 600:
                if self._correction._prev_hypothesis:  # only endpoint if we actually typed something
                    logger.info(f"[StreamingEngine] Smart Endpoint (silence: {trailing_silence_ms:.0f}ms)")
                    self._correction.flush()
                    self._correction.commit_window()
                    self._recorder.clear()
                    return # Must return so we don't transcribe the wiped audio!

        if speech is None:
            return

        tmp = _write_temp_wav(speech, RATE)
        if tmp is None:
            return

        try:
            prompt = self._get_context()
            with self._lock:
                result = self._transcriber.transcribe_streaming(
                    tmp, initial_prompt=prompt
                )
        finally:
            _remove(tmp)

        # Improvement 1: confidence gate
        if result.avg_log_prob < STREAM_LOG_PROB_THRESHOLD:
            logger.info(
                f"[StreamingEngine] low confidence "
                f"({result.avg_log_prob:.3f}) — skipped"
            )
            return

        if not result.text:
            return

        formatted_text = formatting.apply_formatting(result.text)

        logger.info(f"[StreamingEngine] hypothesis: '{formatted_text}'")
        self._correction.on_partial(formatted_text)


# ── Helpers ──────────────────────────────────────────────

def _write_temp_wav(audio: np.ndarray, rate: int) -> str | None:
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            path = f.name
        sf.write(path, audio, rate)
        return path
    except Exception as e:
        logger.exception(e)
        return None


def _remove(path: str):
    try:
        if os.path.exists(path):
            os.unlink(path)
    except Exception as e:
        logger.exception(e)
