"""
app.py — Wispr Clone orchestrator.

CLI flags
─────────
  python app.py                  Normal mode (streaming + final inject)
  python app.py --final-only     Partials shown in overlay only; only
                                 final text is injected into the app
"""

import argparse
import logging
import os
import tempfile
import threading

import numpy as np
import rumps
import soundfile as sf

from audio_processing import process_audio
from config import MIN_RECORDING_SECONDS, RATE, WHISPER_MODEL_SIZE, PUNCTUATION_ENABLED
from context_memory import ContextMemory
from correction_engine import CorrectionEngine
from hotkeys import HotkeyListener
from injector import backspace, inject_text
from overlay import TranscriptOverlay
from punctuation import restore_punctuation
from recorder import AudioRecorder
from streaming_engine import StreamingEngine
from transcribe import Transcriber
from vad import SileroVAD
from config import FINAL_LOG_PROB_THRESHOLD

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)


# ── Argument parsing (done before rumps starts) ───────────

def _parse_args():
    parser = argparse.ArgumentParser(description="Wispr Clone")
    parser.add_argument(
        "--final-only",
        action="store_true",
        help=(
            "Streaming runs but only final transcription is injected. "
            "Partials are previewed in the overlay only."
        ),
    )
    return parser.parse_args()


# ── App ──────────────────────────────────────────────────

class WisprClone(rumps.App):

    def __init__(self, final_only: bool = False):
        super().__init__("🎙️", quit_button=None)

        mode_label = "final-only" if final_only else "streaming"
        self.menu = [f"Mode: {mode_label}", "Status: Ready", None, "Quit"]

        self._final_only = final_only

        # ── Shared transcription mutex ────────────────
        self._transcription_lock = threading.Lock()

        # ── Subsystems ───────────────────────────────
        self._vad         = SileroVAD()
        self._transcriber = Transcriber(WHISPER_MODEL_SIZE)
        self._recorder    = AudioRecorder()
        self._context     = ContextMemory()

        # Improvement 7: overlay (must be created on main thread)
        self._overlay = TranscriptOverlay.create()

        self._correction = CorrectionEngine(
            inject_fn    = inject_text,
            backspace_fn = backspace,
            final_only   = final_only,
            overlay      = self._overlay,
        )

        self._streaming = StreamingEngine(
            recorder           = self._recorder,
            transcriber        = self._transcriber,
            correction_engine  = self._correction,
            transcription_lock = self._transcription_lock,
            vad                = self._vad,
            get_context_fn     = self._context.get_prompt,   # Improvement 2
        )

        self._hotkeys = HotkeyListener(
            start_cb       = self.start_recording,
            stop_cb        = self.stop_recording_and_transcribe,
            is_recording_fn= lambda: self._recording,
        )

        self._recording = False
        self._hotkeys.start()

        logger.info(f"Wispr Clone ready [mode={mode_label}]")

    # ── Recording: start ─────────────────────────────────

    def start_recording(self):
        if self._recording:
            return

        logger.info("=== START RECORDING ===")
        self._recording = True
        self.title = "🔴"

        self._correction.reset()
        self._recorder.start()
        self._streaming.start()
        self._overlay.show()

    # ── Recording: stop + final transcription ────────────

    def stop_recording_and_transcribe(self):
        if not self._recording:
            return

        logger.info("=== STOP RECORDING ===")
        self._recording = False
        self.title = "⏳"

        self._streaming.stop()

        audio_np = self._recorder.snapshot()
        self._recorder.stop()

        duration = len(audio_np) / RATE
        logger.info(f"Recorded {duration:.2f}s")

        if duration < MIN_RECORDING_SECONDS:
            logger.info("Too short — ignoring")
            self.title = "🎙️"
            self._overlay.hide()
            return

        threading.Thread(
            target=self._run_final_transcription,
            args=(audio_np,),
            daemon=True,
            name="FinalTranscription",
        ).start()

    # ── Final transcription ───────────────────────────────

    def _run_final_transcription(self, audio_np: np.ndarray):
        tmp_path = None
        try:
            logger.info("[Final] pipeline starting")

            processed = process_audio(audio_np, RATE)
            speech    = self._vad.filter_speech(processed, RATE)

            if speech is None:
                logger.info("[Final] no speech detected")
                return

            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                tmp_path = f.name
            sf.write(tmp_path, speech, RATE)

            # Improvement 2: include cross-session context as prompt
            prompt = self._context.get_prompt()

            with self._transcription_lock:
                result = self._transcriber.transcribe_final(
                    tmp_path, initial_prompt=prompt
                )

            # Improvement 1: confidence gate on final too
            if result.avg_log_prob < FINAL_LOG_PROB_THRESHOLD:
                logger.warning(
                    f"[Final] low confidence ({result.avg_log_prob:.3f}) — discarded"
                )
                return

            final_text = result.text

            # Improvement 5: punctuation restoration
            if PUNCTUATION_ENABLED and final_text:
                final_text = restore_punctuation(final_text)

            logger.info(f"[Final] '{final_text}'")

            if final_text:
                # Improvement 6: update cross-session context
                self._context.append(final_text)

                self._correction.on_final(final_text)

        except Exception as e:
            logger.exception(e)

        finally:
            self.title = "🎙️"
            # Keep overlay visible briefly so user can read final text
            threading.Timer(2.0, self._overlay.hide).start()
            if tmp_path and os.path.exists(tmp_path):
                os.unlink(tmp_path)
            logger.info("[Final] cleanup complete")

    # ── Menu ─────────────────────────────────────────────

    @rumps.clicked("Quit")
    def quit_app(self, _):
        logger.info("Quitting")
        rumps.quit_application()


# ── Entry point ──────────────────────────────────────────

if __name__ == "__main__":
    args = _parse_args()
    WisprClone(final_only=args.final_only).run()