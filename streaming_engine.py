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

        self._active = False
        self._thread = None

    def start(self):
        self._active = True
        self._thread = threading.Thread(
            target=self._loop, daemon=True, name="StreamingEngine"
        )
        self._thread.start()
        logger.info("[StreamingEngine] started")

    def stop(self):
        self._active = False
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
        audio_np = audio_np[-window_samples:]

        if len(audio_np) / RATE < MIN_STREAM_AUDIO_SECONDS:
            return

        logger.info(f"[StreamingEngine] window {len(audio_np)/RATE:.2f}s")

        processed = process_audio(audio_np, RATE)
        speech    = self._vad.filter_speech(processed, RATE)

        if speech is None:
            logger.info("[StreamingEngine] no speech")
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

        logger.info(f"[StreamingEngine] hypothesis: '{result.text}'")
        self._correction.on_partial(result.text)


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
