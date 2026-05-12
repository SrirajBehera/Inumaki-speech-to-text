import logging
import numpy as np
import torch

from silero_vad import (
    load_silero_vad,
    get_speech_timestamps
)

import threading

logger = logging.getLogger(__name__)

class SileroVAD:
    
    def __init__(self):
        logger.info("Loading Silero VAD model")
        self.model = load_silero_vad()
        self._lock = threading.Lock()
        logger.info("Silero VAD loaded")

    def filter_speech(
        self,
        audio_data: np.ndarray,
        sample_rate: int = 16000
    ) -> np.ndarray | None:
        logger.info("Running VAD speech detection")

        with self._lock:
            # Silero expects torch tensor
            audio_tensor = torch.from_numpy(audio_data)

        speech_timestamps = get_speech_timestamps(
            audio_tensor,
            self.model,
            sampling_rate=sample_rate,
            # Detection tuning
            threshold=0.5,
            # Minimum speech chunk
            min_speech_duration_ms=250,
            # Minimum silence between speech chunks
            min_silence_duration_ms=200,
            # Padding around speech
            speech_pad_ms=100,
        )

        if not speech_timestamps:
            logger.info("No speech detected")
            return None, 0.0

        logger.info(
            f"Detected {len(speech_timestamps)} speech segments"
        )

        speech_chunks = []

        for segment in speech_timestamps:
            start = segment["start"]
            end = segment["end"]
            chunk = audio_data[start:end]
            speech_chunks.append(chunk)

        combined_audio = np.concatenate(speech_chunks)

        logger.info(
            f"Speech-only audio length: "
            f"{len(combined_audio) / sample_rate:.2f}s"
        )

        # Calculate trailing silence
        last_end_sample = speech_timestamps[-1]["end"]
        trailing_samples = len(audio_data) - last_end_sample
        trailing_silence_ms = (trailing_samples / sample_rate) * 1000.0

        return combined_audio.astype(np.float32), trailing_silence_ms