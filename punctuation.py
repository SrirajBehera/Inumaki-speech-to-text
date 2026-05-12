"""
punctuation.py — Punctuation restoration.

Lightweight rule-based post-processor. Whisper small.en already
produces decent punctuation; this just ensures consistency:
- Capitalise the first letter
- Add a trailing period if no terminal punctuation
- Collapse multiple spaces
"""

import re
import logging

logger = logging.getLogger(__name__)

# Words that typically precede a pause / comma
_COMMA_WORDS = {
    "and", "but", "or", "so", "yet", "however",
    "therefore", "although", "because", "while",
}

_TERMINAL = set(".?!…")


def restore_punctuation(text: str) -> str:
    """Apply lightweight punctuation fixes to transcribed text."""
    if not text:
        return text

    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()

    # Capitalise first character
    text = text[0].upper() + text[1:]

    # Add trailing period if missing
    if text[-1] not in _TERMINAL:
        text += "."

    logger.debug(f"[Punctuation] → '{text}'")
    return text
