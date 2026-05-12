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
        
        logging.info("Wispr Clone Started")

        self._start_hotkey_listener()

    # ----------------------------------------
    # HOTKEY LISTENER
    # ----------------------------------------
    def _start_hotkey_listener(self):

        def on_press(key):
            try:
                if key == keyboard.Key.ctrl_l and not self.recording:
                    logging.info("Hotkey pressed → start recording")
                    self.start_recording()
            except Exception as e:
                logging.exception(e)

        def on_release(key):
            try:
                if key == keyboard.Key.ctrl_l and self.recording:
                    logging.info("Hotkey released → stop recording")
                    self.stop_recording_and_transcribe()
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

        # with tempfile.NamedTemporaryFile(
        #     suffix=".wav",
        #     delete=False
        # ) as f:

        #     tmp_path = f.name

        # logging.info(f"Saving temp audio: {tmp_path}")

        # with wave.open(tmp_path, 'wb') as wf:
        #     wf.setnchannels(CHANNELS)
        #     wf.setsampwidth(
        #         self.audio.get_sample_size(FORMAT)
        #     )
        #     wf.setframerate(RATE)
        #     wf.writeframes(b''.join(self.frames))

        # threading.Thread(
        #     target=self._run_transcription,
        #     args=(tmp_path,),
        #     daemon=True
        # ).start()

    # ----------------------------------------
    # TRANSCRIPTION
    # ----------------------------------------
    def _run_transcription(self, audio_path):

        try:

            logging.info("Starting transcription")

            cleaned_text = self.transcriber.transcribe(
                audio_path
            )

            logging.info(
                f"Transcription: {cleaned_text}"
            )

            if cleaned_text:
                self._type_text(cleaned_text)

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

        logging.info("Injecting text into active app")

        try:
            process = subprocess.Popen(
                ['pbcopy'],
                stdin=subprocess.PIPE
            )

            process.communicate(text.encode('utf-8'))

            time.sleep(0.1)

            os.system(
                """osascript -e 'tell application "System Events" to keystroke "v" using command down'"""
            )

        except Exception as e:
            logging.exception(e)

    @rumps.clicked("Quit")
    def quit_app(self, _):

        logging.info("Quitting app")

        rumps.quit_application()


if __name__ == "__main__":
    WisprClone().run()