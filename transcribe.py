import logging

from faster_whisper import WhisperModel

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

class Transcriber:

    def __init__(self, model_size="small.en"):

        logging.info(
            f"Loading streaming Whisper model: {model_size}"
        )

        # ----------------------------------------
        # FAST STREAMING MODEL (Metal)
        # ----------------------------------------
        self.streaming_model = WhisperModel(
            model_size,
            device="auto",
            compute_type="int8"
        )

        logging.info(
            "Streaming Whisper model loaded"
        )

        # ----------------------------------------
        # STABLE FINAL MODEL (CPU)
        # ----------------------------------------
        logging.info(
            "Loading final Whisper model (CPU)"
        )

        self.final_model = WhisperModel(
            model_size,
            device="cpu",
            compute_type="int8"
        )

        logging.info(
            "Final Whisper CPU model loaded"
        )

    # ----------------------------------------
    # STREAMING TRANSCRIPTION
    # ----------------------------------------
    def transcribe_streaming(self, audio_path):

        logging.info(
            f"Streaming transcribing: {audio_path}"
        )

        segments, _ = self.streaming_model.transcribe(
            audio_path,
            beam_size=1,
            language="en",
            condition_on_previous_text=False
        )

        text = " ".join(
            seg.text.strip()
            for seg in segments
        )

        logging.info(
            f"Streaming transcription: {text}"
        )

        return text.strip()

    # ----------------------------------------
    # FINAL TRANSCRIPTION
    # ----------------------------------------
    def transcribe_final(self, audio_path):

        logging.info(
            f"Final transcribing: {audio_path}"
        )

        segments, _ = self.final_model.transcribe(
            audio_path,
            beam_size=5,
            language="en",
            condition_on_previous_text=False
        )

        text = " ".join(
            seg.text.strip()
            for seg in segments
        )

        logging.info(
            f"Final transcription: {text}"
        )

        return text.strip()