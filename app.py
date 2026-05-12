import rumps
import pyaudio
import threading
import tempfile
import os
import time
import logging
import subprocess
import numpy as np
import soundfile as sf
from audio_processing import process_audio
from pynput import keyboard
from vad import SileroVAD
from transcribe import Transcriber
from injector import inject_text
from threading import Lock

# -----------------------------
# Logging
# -----------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

# -----------------------------
# Audio Config
# -----------------------------
CHUNK = 1024
FORMAT = pyaudio.paInt16
CHANNELS = 1
RATE = 16000
MIN_RECORDING_SECONDS = 0.8

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

class WisprClone(rumps.App):
    def __init__(self):
        super().__init__("🎙️", quit_button=None)

        self.menu = [
            "Status: Ready",
            None,
            "Quit"
        ]

        self.recording = False
        self.frames = []

        self.audio = pyaudio.PyAudio()
        self.stream = None

        self.vad = SileroVAD()
        self.transcriber = Transcriber()
        
        self.transcription_lock = Lock()
        
        # ----------------------------------------
        # Streaming state
        # ----------------------------------------
        self.streaming_enabled = True

        self.partial_transcript = ""

        self.streaming_thread = None

        self.streaming_active = False
        
        logging.info("Wispr Clone Started")

        self._start_hotkey_listener()

    # ----------------------------------------
    # HOTKEY LISTENER
    # ----------------------------------------
    def _start_hotkey_listener(self):

        current_keys = set()

        def on_press(key):

            try:

                current_keys.add(key)

                combo_pressed = (
                    keyboard.Key.ctrl_l in current_keys and
                    keyboard.Key.shift in current_keys and
                    hasattr(key, "char") and
                    key.char and
                    key.char.lower() == "t"
                )

                if combo_pressed:

                    # ----------------------------------------
                    # TOGGLE MODE
                    # ----------------------------------------
                    if not self.recording:

                        logging.info(
                            "Hotkey toggle → START recording"
                        )

                        self.start_recording()

                    else:

                        logging.info(
                            "Hotkey toggle → STOP recording"
                        )

                        self.stop_recording_and_transcribe()

                    # Prevent repeated triggers
                    time.sleep(0.4)

            except Exception as e:
                logging.exception(e)

        def on_release(key):

            try:

                if key in current_keys:
                    current_keys.remove(key)

            except Exception as e:
                logging.exception(e)

        listener = keyboard.Listener(
            on_press=on_press,
            on_release=on_release
        )

        listener.daemon = True
        listener.start()

        logging.info("Hotkey listener started")
        
    # ----------------------------------------
    # RECORDING
    # ----------------------------------------
    def start_recording(self):

        if self.recording:
            return

        logging.info("Recording started")

        self.recording = True
        self.streaming_active = True
        self.partial_transcript = ""
        self.title = "🔴"

        self.frames = []

        self.stream = self.audio.open(
            format=FORMAT,
            channels=CHANNELS,
            rate=RATE,
            input=True,
            frames_per_buffer=CHUNK
        )

        threading.Thread(
            target=self._record_loop,
            daemon=True
        ).start()
        
        if self.streaming_enabled:

            self.streaming_thread = threading.Thread(
                target=self._streaming_loop,
                daemon=True
            )

            self.streaming_thread.start()
            
    def _streaming_loop(self):

        logging.info(
            "Streaming transcription started"
        )

        while True:

            try:

                # Exit condition
                if not self.streaming_active:
                    break

                # Wait before processing
                time.sleep(2.0)

                # Need enough audio
                if len(self.frames) < 10:
                    continue

                self._process_partial_transcription()

            except Exception as e:

                logging.exception(e)

        logging.info(
            "Streaming transcription stopped"
        )
    
    def _process_partial_transcription(self):

        try:

            logging.info(
                "Processing partial transcription"
            )

            # ----------------------------------------
            # Copy current audio safely
            # ----------------------------------------
            audio_bytes = b''.join(self.frames)

            audio_np = np.frombuffer(
                audio_bytes,
                dtype=np.int16
            ).astype(np.float32)

            audio_np = audio_np / 32768.0
            
            # ----------------------------------------
            # Keep only recent audio window
            # ----------------------------------------
            STREAMING_WINDOW_SECONDS = 6

            max_samples = (
                RATE * STREAMING_WINDOW_SECONDS
            )

            if len(audio_np) > max_samples:

                audio_np = audio_np[-max_samples:]

            # Skip tiny buffers
            duration = len(audio_np) / RATE

            if duration < 1.0:
                return

            # ----------------------------------------
            # Process audio
            # ----------------------------------------
            processed_audio = process_audio(
                audio_np,
                RATE
            )

            speech_audio = self.vad.filter_speech(
                processed_audio,
                RATE
            )

            if speech_audio is None:
                return

            # ----------------------------------------
            # Save temp partial audio
            # ----------------------------------------
            with tempfile.NamedTemporaryFile(
                suffix=".wav",
                delete=False
            ) as f:

                temp_path = f.name

            sf.write(
                temp_path,
                speech_audio,
                RATE
            )

            # ----------------------------------------
            # Transcribe
            # ----------------------------------------
            with self.transcription_lock:
                partial_text = self.transcriber.transcribe_streaming(
                    temp_path
                )

            os.unlink(temp_path)

            if not partial_text:
                return

            # ----------------------------------------
            # Incremental diff
            # ----------------------------------------
            old_words = self.partial_transcript.split()
            new_words = partial_text.split()

            incremental_words = new_words[len(old_words):]

            incremental = " ".join(
                incremental_words
            ).strip()

            if incremental:

                logging.info(
                    f"Incremental text: {incremental}"
                )

                self._type_text(
                    incremental + " "
                )

                self.partial_transcript = partial_text

        except Exception as e:

            logging.exception(e)
            

    def _record_loop(self):

        while self.recording:
            try:
                data = self.stream.read(
                    CHUNK,
                    exception_on_overflow=False
                )
                self.frames.append(data)

            except Exception as e:
                logging.exception(e)

    # ----------------------------------------
    # STOP + TRANSCRIBE
    # ----------------------------------------
    def stop_recording_and_transcribe(self):

        if not self.recording:
            return

        logging.info("Stopping recording")

        self.recording = False
        self.streaming_active = False
        self.title = "⏳"

        self.stream.stop_stream()
        self.stream.close()
        
        # ----------------------------------------
        # Convert raw bytes → numpy
        # ----------------------------------------
        audio_bytes = b''.join(self.frames)

        audio_np = np.frombuffer(
            audio_bytes,
            dtype=np.int16
        ).astype(np.float32)

        # Convert int16 range to float32 (-1 to 1)
        audio_np = audio_np / 32768.0

        # ----------------------------------------
        # Minimum recording length check
        # ----------------------------------------
        duration = len(audio_np) / RATE

        logging.info(f"Recording duration: {duration:.2f}s")

        if duration < MIN_RECORDING_SECONDS:
            logging.info("Recording too short, ignoring")
            self.title = "🎙️"
            return

        # ----------------------------------------
        # Audio cleanup pipeline
        # ----------------------------------------
        logging.info("Processing audio")

        processed_audio = process_audio(
            audio_np,
            RATE
        )
        
        # ----------------------------------------
        # VAD speech filtering
        # ----------------------------------------
        logging.info("Filtering speech using VAD")

        speech_audio = self.vad.filter_speech(
            processed_audio,
            RATE
        )

        if speech_audio is None:

            logging.info("No valid speech found")

            self.title = "🎙️"

            return

        # ----------------------------------------
        # Save cleaned audio
        # ----------------------------------------
        with tempfile.NamedTemporaryFile(
            suffix=".wav",
            delete=False
        ) as f:

            tmp_path = f.name

        logging.info(f"Saving cleaned audio: {tmp_path}")

        sf.write(
            tmp_path,
            speech_audio,
            RATE
        )

        # ----------------------------------------
        # Run transcription
        # ----------------------------------------
        threading.Thread(
            target=self._run_transcription,
            args=(tmp_path,),
            daemon=True
        ).start()

    # ----------------------------------------
    # TRANSCRIPTION
    # ----------------------------------------
    def _run_transcription(self, audio_path):

        try:

            logging.info("Starting transcription")

            with self.transcription_lock:
                cleaned_text = self.transcriber.transcribe_streaming(
                    audio_path
                )

            logging.info(
                f"Transcription: {cleaned_text}"
            )

            if cleaned_text:
                # ----------------------------------------
                # Final reconciliation
                # ----------------------------------------
                old_words = self.partial_transcript.split()
                final_words = cleaned_text.split()

                remaining_words = final_words[len(old_words):]

                remaining_text = " ".join(
                    remaining_words
                ).strip()

                logging.info(
                    f"Remaining final text: {remaining_text}"
                )

                if remaining_text:
                    self._type_text(
                        remaining_text + " "
                    )

                # Reset state
                self.partial_transcript = ""

        except Exception as e:
            logging.exception(e)

        finally:

            self.title = "🎙️"

            if os.path.exists(audio_path):
                os.unlink(audio_path)

            logging.info("Cleanup complete")
            
    # ----------------------------------------
    # TYPE TEXT
    # ----------------------------------------
    def _type_text(self, text):

        logging.info(
            "Injecting text into active app"
        )

        inject_text(text)
        

    @rumps.clicked("Quit")
    def quit_app(self, _):

        logging.info("Quitting app")

        rumps.quit_application()


if __name__ == "__main__":
    WisprClone().run()