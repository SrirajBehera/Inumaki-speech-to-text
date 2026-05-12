"""
transcribe.py — Whisper transcription with confidence scores.

avg_log_prob returned so callers can gate on confidence.
initial_prompt parameter for Whisper context continuity.

Both methods return TranscriptionResult(text, avg_log_prob).
"""

import logging
from dataclasses import dataclass

from faster_whisper import WhisperModel

from config import WHISPER_MODEL_SIZE

logger = logging.getLogger(__name__)


@dataclass
class TranscriptionResult:
    text: str
    avg_log_prob: float   # 0.0 = perfect, -inf = no confidence

    @property
    def is_confident(self) -> bool:
        """True if the model was reasonably sure about the output."""
        return self.avg_log_prob > -0.6   # STREAM_LOG_PROB_THRESHOLD


class Transcriber:

    def __init__(self, model_size: str = WHISPER_MODEL_SIZE):
        logger.info(f"Loading streaming model: {model_size}")
        self.streaming_model = WhisperModel(
            model_size, device="auto", compute_type="int8"
        )
        logger.info("Streaming model loaded")

        logger.info("Loading final model (CPU)")
        self.final_model = WhisperModel(
            model_size, device="cpu", compute_type="int8"
        )
        logger.info("Final model loaded")

    # ── Streaming (fast, beam=1) ────────────────────────

    def transcribe_streaming(
        self,
        audio_path: str,
        initial_prompt: str = "",
    ) -> TranscriptionResult:

        logger.info(f"[Streaming] transcribing: {audio_path}")

        def _run(prompt):
            segments, _ = self.streaming_model.transcribe(
                audio_path,
                beam_size=1,
                best_of=1,
                language="en",
                condition_on_previous_text=False,
                vad_filter=False,
                temperature=0.0,
                compression_ratio_threshold=2.4,
                log_prob_threshold=-1.0,
                no_speech_threshold=0.5,
                initial_prompt=prompt or None,
            )
            return list(segments)

        try:
            segs = _run(initial_prompt)
        except ValueError as e:
            if "MatMul" in str(e) and initial_prompt:
                logger.warning("[Streaming] MatMul error with prompt, retrying without...")
                segs = _run("")
            else:
                raise

        text = " ".join(s.text.strip() for s in segs).strip()
        avg_lp = sum(s.avg_logprob for s in segs) / len(segs) if segs else -999.0

        result = TranscriptionResult(text=text, avg_log_prob=avg_lp)
        logger.info(f"[Streaming] '{text}' (avg_log_prob={avg_lp:.3f})")
        return result

    # ── Final (accurate, beam=5) ────────────────────────

    def transcribe_final(
        self,
        audio_path: str,
        initial_prompt: str = "",
    ) -> TranscriptionResult:

        logger.info(f"[Final] transcribing: {audio_path}")

        def _run(prompt):
            segments, _ = self.final_model.transcribe(
                audio_path,
                beam_size=5,
                language="en",
                condition_on_previous_text=False,
                initial_prompt=prompt or None,
            )
            return list(segments)

        try:
            segs = _run(initial_prompt)
        except ValueError as e:
            if "MatMul" in str(e) and initial_prompt:
                logger.warning("[Final] MatMul error with prompt, retrying without...")
                segs = _run("")
            else:
                raise

        text = " ".join(s.text.strip() for s in segs).strip()
        avg_lp = sum(s.avg_logprob for s in segs) / len(segs) if segs else -999.0

        result = TranscriptionResult(text=text, avg_log_prob=avg_lp)
        logger.info(f"[Final] '{text}' (avg_log_prob={avg_lp:.3f})")
        return result