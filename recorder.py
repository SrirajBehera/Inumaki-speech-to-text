"""
recorder.py — Microphone capture and frame buffering.

Owns the PyAudio stream lifecycle. Everything else reads
frames via snapshot() — no direct access to self.frames.
"""

import logging
import threading

import numpy as np
import pyaudio

from config import CHUNK, FORMAT, CHANNELS, RATE

logger = logging.getLogger(__name__)


class AudioRecorder:
    """
    Opens the mic, accumulates raw PCM frames, and exposes
    thread-safe snapshots as float32 numpy arrays.
    """

    def __init__(self):
        self._audio   = pyaudio.PyAudio()
        self._stream  = None
        self._frames  = []
        self._lock    = threading.Lock()
        self._active  = False
        self._thread  = None

    # ────────────────────────────────────────
    # PUBLIC API
    # ────────────────────────────────────────

    def start(self):
        """Open the mic and start buffering frames."""
        if self._active:
            return

        logger.info("Opening microphone")

        self._frames  = []
        self._active  = True

        self._stream = self._audio.open(
            format=FORMAT,
            channels=CHANNELS,
            rate=RATE,
            input=True,
            frames_per_buffer=CHUNK,
        )

        self._thread = threading.Thread(
            target=self._capture_loop,
            daemon=True,
            name="AudioCaptureLoop",
        )
        self._thread.start()

        logger.info("Microphone capture started")

    def stop(self):
        """Stop capture and close the mic stream."""
        if not self._active:
            return

        logger.info("Stopping microphone")

        self._active = False

        if self._stream:
            self._stream.stop_stream()
            self._stream.close()
            self._stream = None

        logger.info("Microphone capture stopped")

    def snapshot(self) -> np.ndarray:
        """
        Return a float32 numpy array of all frames captured so far.
        Thread-safe — callers never hold a reference to internal list.
        """
        with self._lock:
            raw = b"".join(self._frames)

        if not raw:
            return np.array([], dtype=np.float32)

        audio = (
            np.frombuffer(raw, dtype=np.int16)
            .astype(np.float32)
        )
        audio /= 32768.0
        return audio

    @property
    def frame_count(self) -> int:
        with self._lock:
            return len(self._frames)

    def clear(self):
        """Clear the audio buffer. Used for Smart Endpointing."""
        with self._lock:
            self._frames = []

    @property
    def duration(self) -> float:
        """Approximate duration of buffered audio in seconds."""
        return self.frame_count * CHUNK / RATE

    # ────────────────────────────────────────
    # INTERNAL
    # ────────────────────────────────────────

    def _capture_loop(self):
        while self._active:
            try:
                data = self._stream.read(
                    CHUNK,
                    exception_on_overflow=False,
                )
                with self._lock:
                    self._frames.append(data)
            except Exception as e:
                if self._active:
                    logger.exception(e)
