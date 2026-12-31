"""Shared utility functions for shield analysis."""

from __future__ import annotations

import unicodedata
from typing import Any

from langid.langid import LanguageIdentifier, model

from core.logger import get_logger
from domain.shield.contract import ENTITY_VALID_LANGUAGES

logger = get_logger("shield.utils")

# ---------------------------------------------------------------------------
# Language detection
# ---------------------------------------------------------------------------

_language_identifier = None


def get_language_identifier() -> LanguageIdentifier:
    """Get or create singleton language identifier."""
    global _language_identifier
    if _language_identifier is None:
        _language_identifier = LanguageIdentifier.from_modelstring(model, norm_probs=True)
        _language_identifier.set_languages(ENTITY_VALID_LANGUAGES)
    return _language_identifier


def detect_language(text: str) -> str:
    """Detect the language of *text* and return the ISO-639-1 code."""
    lang, _confidence = detect_language_with_confidence(text)
    return lang


def detect_language_with_confidence(text: str) -> tuple[str, float]:
    """Detect language and return ``(language, confidence)``."""
    identifier = get_language_identifier()
    lang, confidence = identifier.classify(text)
    return lang, float(confidence)


# ---------------------------------------------------------------------------
# Confusable character normalization (shared by entity scanner & image_data)
# ---------------------------------------------------------------------------

CONFUSABLE_CHAR_REPLACEMENTS: dict[str, str] = {
    "0": "o",
    "1": "l",
    "3": "e",
    "4": "a",
    "5": "s",
    "6": "g",
    "7": "t",
    "8": "b",
    "|": "l",
}


def has_alpha_neighbor(chars: list[str], index: int) -> bool:
    """Check whether the character at *index* has an alphabetic neighbour."""
    prev_alpha = index > 0 and chars[index - 1].isalpha()
    next_alpha = index + 1 < len(chars) and chars[index + 1].isalpha()
    return prev_alpha or next_alpha


def has_uppercase_neighbor(chars: list[str], index: int) -> bool:
    """Check whether the character at *index* has an uppercase neighbour."""
    prev_upper = index > 0 and chars[index - 1].isalpha() and chars[index - 1].isupper()
    next_upper = index + 1 < len(chars) and chars[index + 1].isalpha() and chars[index + 1].isupper()
    return prev_upper or next_upper


def normalize_confusable_text(text: str) -> str:
    """Replace confusable characters that sit next to letters."""
    chars = list(text)
    normalized: list[str] = []
    for index, char in enumerate(chars):
        replacement = CONFUSABLE_CHAR_REPLACEMENTS.get(char)
        if replacement is None:
            normalized.append(char)
            continue
        if not has_alpha_neighbor(chars, index):
            normalized.append(char)
            continue
        if replacement.isalpha() and has_uppercase_neighbor(chars, index):
            normalized.append(replacement.upper())
        else:
            normalized.append(replacement)
    return "".join(normalized)


def normalize_keyword(value: str) -> str:
    """NFKC-normalize, strip diacritics, and casefold."""
    normalized = unicodedata.normalize("NFKC", value)
    without_diacritics = "".join(
        char
        for char in unicodedata.normalize("NFD", normalized)
        if unicodedata.category(char) != "Mn"
    )
    return without_diacritics.casefold()


# ---------------------------------------------------------------------------
# Safe numeric coercion (shared by image_data & image_file_analyzer)
# ---------------------------------------------------------------------------


def safe_int(value: Any) -> int:
    """Coerce *value* to ``int``, returning ``0`` on failure."""
    try:
        return int(float(value))
    except Exception:
        return 0


def safe_float(value: Any) -> float | None:
    """Coerce *value* to ``float``, returning ``None`` on failure."""
    try:
        return float(value)
    except Exception:
        return None
