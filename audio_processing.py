import logging

import numpy as np


logger = logging.getLogger(__name__)

def normalize_audio(audio_data: np.ndarray) -> np.ndarray:
    """
    Normalize audio volume to a consistent level.
    """

    max_val = np.max(np.abs(audio_data))

    if max_val == 0:
        return audio_data

    normalized = audio_data / max_val

    # keep some headroom
    normalized = normalized * 0.95

    return normalized.astype(np.float32)


def trim_silence(
    audio_data: np.ndarray,
    sample_rate: int,
    threshold: float = 0.01,
    padding_ms: int = 100,
) -> np.ndarray:
    """
    Remove leading/trailing silence.
    """

    abs_audio = np.abs(audio_data)

    non_silent_indices = np.where(abs_audio > threshold)[0]

    if len(non_silent_indices) == 0:
        return audio_data

    padding = int(sample_rate * (padding_ms / 1000))

    start = max(0, non_silent_indices[0] - padding)
    end = min(len(audio_data), non_silent_indices[-1] + padding)

    return audio_data[start:end]


def reduce_noise(
    audio_data: np.ndarray,
    sample_rate: int,
) -> np.ndarray:
    """
    Apply spectral noise reduction safely.
    """

    # ----------------------------------------
    # Skip near-silent audio
    # ----------------------------------------
    rms = np.sqrt(np.mean(audio_data ** 2))

    logger.info(f"Audio RMS: {rms:.6f}")

    # Near silence
    if rms < 0.005:

        logger.info(
            "Audio too quiet, skipping noise reduction"
        )

        return audio_data.astype(np.float32)

    try:
        import noisereduce as nr  # lazy — avoids loky worker boot at startup

        noise_sample_duration = 0.5

        noise_sample_size = int(
            sample_rate * noise_sample_duration
        )

        noise_sample = audio_data[:noise_sample_size]

        reduced_noise = nr.reduce_noise(
            y=audio_data,
            sr=sample_rate,
            y_noise=noise_sample,
            stationary=True,
        )

        return reduced_noise.astype(np.float32)

    except Exception as e:

        logger.exception(
            f"Noise reduction failed: {e}"
        )

        return audio_data.astype(np.float32)

def process_audio(
    audio_data: np.ndarray,
    sample_rate: int,
) -> np.ndarray:
    """
    Full audio cleanup pipeline.
    """

    # Step 1 — trim silence
    logger.info("Trimming silence...")
    audio_data = trim_silence(audio_data, sample_rate)

    # Step 2 — normalize volume
    logger.info("Normalizing audio...")
    audio_data = normalize_audio(audio_data)

    return audio_data