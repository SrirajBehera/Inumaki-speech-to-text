import logging

from faster_whisper import WhisperModel

logger = logging.getLogger(__name__)


class Transcriber:

    def __init__(
        self,
        model_size: str = "small.en"
    ):

        logger.info(
            f"Loading Whisper model: {model_size}"
        )

        self.model = WhisperModel(
            model_size,

            # Apple Silicon
            device="auto",

            # Faster inference
            compute_type="int8"
        )

        logger.info("Whisper model loaded")

    def transcribe(
        self,
        audio_path: str
    ) -> str:

        logger.info(
            f"Transcribing audio: {audio_path}"
        )

        segments, info = self.model.transcribe(
            audio_path,

            # English optimized
            language="en",

            # Better latency
            beam_size=1,

            # Prevent weird context carryover
            condition_on_previous_text=False,

            # Built-in VAD
            vad_filter=False
        )

        text_segments = []

        for segment in segments:

            cleaned = segment.text.strip()

            if cleaned:
                text_segments.append(cleaned)

        final_text = " ".join(text_segments)

        logger.info(
            f"Final transcription: {final_text}"
        )

        return final_text.strip()