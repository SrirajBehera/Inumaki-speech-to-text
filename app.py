"""
app.py — Inumaki orchestrator.

CLI flags (via `cursedspeech` entry point)
──────────────────────────────────────────
  cursedspeech start                  Normal mode (streaming + final inject)
  cursedspeech start --final-only     Partials shown in overlay only; only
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
from PyObjCTools import AppHelper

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
    parser = argparse.ArgumentParser(
        prog="cursedspeech",
        description="Inumaki — Production-grade streaming dictation engine (cursedspeech start)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # ── start subcommand ──────────────────────────────
    start_parser = subparsers.add_parser(
        "start",
        help="Start the Inumaki dictation engine.",
    )
    start_parser.add_argument(
        "--final-only",
        action="store_true",
        help=(
            "Streaming runs but only final transcription is injected. "
            "Partials are previewed in the overlay only."
        ),
    )
    return parser.parse_args()


# ── App ──────────────────────────────────────────────────

class InumakiApp(rumps.App):

    def __init__(self, final_only: bool = False):
        super().__init__("Inumaki", quit_button=None)
        self.title = "🎙️"

        self._llm_enabled = False
        self._streaming_enabled = not final_only

        self.toggle_menu = rumps.MenuItem("Start Recording", callback=self.toggle_recording_ui)
        self.status_menu = rumps.MenuItem("Status: Ready")
        self.duration_menu = rumps.MenuItem("Duration: 00:00")
        
        self.llm_menu = rumps.MenuItem("✨ LLM Text Repair: OFF", callback=self.toggle_llm)
        self.streaming_menu = rumps.MenuItem("⚡️ Live Streaming: ON" if self._streaming_enabled else "⚡️ Live Streaming: OFF", callback=self.toggle_streaming)
        
        self.quit_menu = rumps.MenuItem("Quit Inumaki", callback=self.quit_app)
        
        self.menu = [
            self.toggle_menu,
            "-",
            self.status_menu,
            self.duration_menu,
            "-",
            self.llm_menu,
            self.streaming_menu,
            "-",
            self.quit_menu
        ]

        import time
        self._time = time
        self.recording_start_time = None
        self.timer = rumps.Timer(self._update_timer, 1)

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
        
        self._overlay.update_flags(self._streaming_enabled, self._llm_enabled)

        logger.info(f"Inumaki (cursedspeech start) ready [mode={'final-only' if final_only else 'streaming'}]")

    # ── UI Callbacks ───────────────────────────────────────

    def toggle_llm(self, sender):
        self._llm_enabled = not self._llm_enabled
        sender.title = "✨ LLM Text Repair: ON" if self._llm_enabled else "✨ LLM Text Repair: OFF"
        logger.info(f"LLM Processing set to {self._llm_enabled}")
        self._overlay.update_flags(self._streaming_enabled, self._llm_enabled)

    def toggle_streaming(self, sender):
        self._streaming_enabled = not self._streaming_enabled
        sender.title = "⚡️ Live Streaming: ON" if self._streaming_enabled else "⚡️ Live Streaming: OFF"
        self._final_only = not self._streaming_enabled
        self._correction._final_only = self._final_only
        logger.info(f"Streaming mode set to {self._streaming_enabled}")
        self._overlay.update_flags(self._streaming_enabled, self._llm_enabled)

    def toggle_recording_ui(self, _):
        if self._recording:
            self.stop_recording_and_transcribe()
        else:
            self.start_recording()

    def quit_app(self, _):
        rumps.quit_application()

    def _update_timer(self, _):
        if self._recording and self.recording_start_time:
            elapsed = int(self._time.time() - self.recording_start_time)
            mins, secs = divmod(elapsed, 60)
            self.duration_menu.title = f"Duration: {mins:02d}:{secs:02d}"

    # ── Recording: start ─────────────────────────────────

    def start_recording(self):
        if self._recording:
            return

        logger.info("=== START RECORDING ===")
        self._recording = True
        self.title = "🔴"
        
        self.toggle_menu.title = "Stop Recording"
        self.status_menu.title = "Status: 🔴 Recording..."
        self.duration_menu.title = "Duration: 00:00"
        self.recording_start_time = self._time.time()
        self.timer.start()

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
        AppHelper.callAfter(setattr, self, 'title', "⏳")
        self.timer.stop()
        AppHelper.callAfter(setattr, self.toggle_menu, 'title', "Start Recording")
        AppHelper.callAfter(setattr, self.status_menu, 'title', "Status: ⏳ Transcribing...")

        self._streaming.stop()

        audio_np = self._recorder.snapshot()
        self._recorder.stop()

        duration = len(audio_np) / RATE
        logger.info(f"Recorded {duration:.2f}s")

        if duration < MIN_RECORDING_SECONDS:
            logger.info("Too short — ignoring")
            AppHelper.callAfter(setattr, self, 'title', "🎙️")
            AppHelper.callAfter(setattr, self.status_menu, 'title', "Status: Ready")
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
            speech, _ = self._vad.filter_speech(processed, RATE)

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

            if final_text:
                import formatting
                final_text = formatting.apply_formatting(final_text)

            # Phase 9: AI Text Repair Layer
            if self._llm_enabled and final_text:
                AppHelper.callAfter(setattr, self.status_menu, 'title', "Status: 🧠 LLM Processing...")
                import llm
                logger.info("[Final] running LLM text repair...")
                final_text = llm.process_text_with_llm(final_text)
                AppHelper.callAfter(setattr, self.status_menu, 'title', "Status: ⏳ Transcribing...")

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
            AppHelper.callAfter(setattr, self, 'title', "🎙️")
            AppHelper.callAfter(setattr, self.status_menu, 'title', "Status: Ready")
            # Keep overlay visible briefly so user can read final text
            threading.Timer(2.0, self._overlay.hide).start()
            if tmp_path and os.path.exists(tmp_path):
                os.unlink(tmp_path)
            logger.info("[Final] cleanup complete")

def main():
    """Console-scripts entry point: `cursedspeech start [--final-only]`"""
    args = _parse_args()
    InumakiApp(final_only=args.final_only).run()


if __name__ == "__main__":
    main()