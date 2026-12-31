from __future__ import annotations

import re

from presidio_analyzer import RecognizerResult

from domain.shield.validators import (
    fr_id_card_ok,
    fr_nir_ok,
    fr_passport_ok,
    iban_ok,
    ip_address_ok,
    luhn_ok,
    phone_ok,
)

CONTEXTUAL_PLAUSIBLE_MAX_LEN = 96
CONTEXTUAL_PLAUSIBLE_MAX_WORDS = {
    "PERSON": 6,
    "LOCATION": 8,
}
# PERSON / LOCATION keep the alphabetic-name shape guard. Other PF-typed
# wire ids use structured checksum/shape guards (or none).
_CONTEXTUAL_SHAPE_ENTITIES = frozenset({"PERSON", "LOCATION"})

# Existing anonymizer markers (e.g. <PERSON>, <person_2>) must not be re-detected.
PLACEHOLDER_PATTERN = re.compile(r"<+\s*[A-Z][A-Z0-9_:-]*\s*>+", re.IGNORECASE)

# Structured lookalikes that fail checksum/shape must not stay detected.
# Applies where Strong*/loose regex (or ad-hoc contextual labels) fire without
# validation.
_STRUCTURED_GUARD_ENTITIES = frozenset(
    {
        "CREDIT_CARD",
        "IBAN_CODE",
        "FR_NIR",
        "FR_ID_CARD",
        "FR_PASSPORT",
        "IP_ADDRESS",
        "EMAIL_ADDRESS",
        "PHONE_NUMBER",
    }
)

_IBAN_SHAPE_RE = re.compile(
    r"^[A-Z]{2}[0-9]{2}(?:[\s.-]?[A-Z0-9]{1,4}){2,8}$",
    re.IGNORECASE,
)
_PASSPORT_OCR_TRANS = str.maketrans("OILSB", "01158")
_EMAIL_SHAPE_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def placeholder_spans(text: str) -> list[tuple[int, int]]:
    return [(match.start(), match.end()) for match in PLACEHOLDER_PATTERN.finditer(text)]


def overlaps_placeholder(
    start: int,
    end: int,
    spans: list[tuple[int, int]],
) -> bool:
    for placeholder_start, placeholder_end in spans:
        if end <= placeholder_start or start >= placeholder_end:
            continue
        return True
    return False


def _span_text(source_text: str, result: RecognizerResult) -> str | None:
    start = int(result.start)
    end = int(result.end)
    if start < 0 or end <= start or end > len(source_text):
        return None
    return source_text[start:end]


def _looks_pan(value: str) -> bool:
    """True when value is digit-group shaped like a payment card PAN."""
    digits = "".join(char for char in value if char.isdigit())
    if not (13 <= len(digits) <= 19):
        return False
    return all(char.isdigit() or char in " -" for char in value.strip())


def _looks_iban(value: str) -> bool:
    compact = "".join(char for char in value if char.isalnum())
    if not (15 <= len(compact) <= 34):
        return False
    return _IBAN_SHAPE_RE.fullmatch(value.strip()) is not None


def _looks_fr_nir(value: str) -> bool:
    digits = "".join(char for char in value if char.isdigit())
    return len(digits) == 15 and digits[0] in {"1", "2"}


def _looks_fr_nir_body(value: str) -> bool:
    """True for keyless 13-digit NIR bodies (sex digit 1/2)."""
    digits = "".join(char for char in value if char.isdigit())
    return len(digits) == 13 and digits[0] in {"1", "2"} and all(
        char.isdigit() or char in " .-" for char in value.strip()
    )


def _digit_match_is_substring_of_larger_run(
    source_text: str,
    start: int,
    end: int,
) -> bool:
    """True when a digit span was clipped out of a longer digit token."""
    if start > 0 and source_text[start - 1].isdigit():
        return True
    if end < len(source_text) and source_text[end].isdigit():
        return True
    return False


def _passport_normalized(value: str) -> str:
    """Map OCR confusables only in digit slots (keep letter positions)."""
    text = value.strip().upper()
    if len(text) != 9:
        return text
    # Alpha prefix LL + 7 digits.
    if text[0].isalpha() and text[1].isalpha():
        return text[:2] + text[2:].translate(_PASSPORT_OCR_TRANS)
    # Numeric prefix DD + LL + 5 digits.
    return (
        text[:2].translate(_PASSPORT_OCR_TRANS)
        + text[2:4]
        + text[4:].translate(_PASSPORT_OCR_TRANS)
    )


def _looks_email(value: str) -> bool:
    return "@" in value


def _ip_match_is_substring_of_larger_token(
    source_text: str,
    start: int,
    end: int,
) -> bool:
    """True when Presidio clipped a valid IP out of a larger invalid lookalike."""

    def _ip_char(char: str) -> bool:
        return char.isalnum() or char in ".:%"

    if start > 0:
        prev_char = source_text[start - 1]
        if prev_char.isalnum() or prev_char in ":%":
            return True
        if prev_char == "." and start > 1 and source_text[start - 2].isalnum():
            return True
    if end < len(source_text):
        next_char = source_text[end]
        if next_char.isalnum() or next_char in ":%":
            return True
        if next_char == "." and end + 1 < len(source_text) and source_text[end + 1].isalnum():
            return True
    _ = _ip_char
    return False


def guard_contextual(source_text: str, result: RecognizerResult) -> str | None:
    """Shape guards for contextual span-detection entities."""
    entity_type = str(result.entity_type)
    if entity_type not in _CONTEXTUAL_SHAPE_ENTITIES:
        return None

    raw_value = _span_text(source_text, result)
    if raw_value is None:
        return "implausible_contextual"

    normalized = raw_value.strip(" \t\r\n<>[]{}()\"'`.,;:!?")
    if not normalized:
        return "implausible_contextual"
    if "\n" in raw_value or "\r" in raw_value:
        return "implausible_contextual"
    if len(normalized) > CONTEXTUAL_PLAUSIBLE_MAX_LEN:
        return "implausible_contextual"
    if not any(char.isalpha() for char in normalized):
        return "implausible_contextual"
    if len(normalized) < 2:
        return "implausible_contextual"

    max_words = CONTEXTUAL_PLAUSIBLE_MAX_WORDS.get(entity_type, 6)
    if len(normalized.split()) > max_words:
        return "implausible_contextual"

    # Person names are alphabetic; digit-bearing spans belong to structured IDs.
    if entity_type == "PERSON" and any(char.isdigit() for char in normalized):
        return "implausible_contextual"

    return None


def guard_structured(source_text: str, result: RecognizerResult) -> str | None:
    """Checksum/shape guards for regex-like structured entities."""
    entity_type = str(result.entity_type)
    if entity_type not in _STRUCTURED_GUARD_ENTITIES:
        return None

    raw_value = _span_text(source_text, result)
    if raw_value is None:
        return "implausible_structured"

    if entity_type == "CREDIT_CARD":
        if _looks_pan(raw_value) and not luhn_ok(raw_value):
            return "invalid_luhn"
        return None

    if entity_type == "IBAN_CODE":
        # StrongIbanPatternRecognizer scores shape-only; drop failed mod-97.
        if _looks_iban(raw_value) and not iban_ok(raw_value):
            return "invalid_iban_checksum"
        return None

    if entity_type == "FR_NIR":
        if _looks_fr_nir(raw_value) and not fr_nir_ok(raw_value):
            return "invalid_nir_key"
        if _looks_fr_nir_body(raw_value):
            return "incomplete_nir"
        if not _looks_fr_nir(raw_value):
            return "invalid_nir_shape"
        return None

    if entity_type == "FR_ID_CARD":
        start = int(result.start)
        end = int(result.end)
        if start > 0 and source_text[start - 1] == "+":
            return "invalid_fr_id_phone_prefix"
        if _digit_match_is_substring_of_larger_run(source_text, start, end):
            return "invalid_fr_id_substring"
        if not fr_id_card_ok(raw_value):
            return "invalid_fr_id_shape"
        return None

    if entity_type == "FR_PASSPORT":
        # Keep corpus shapes + OCR-tolerant OILSB→digit; drop other alphanum fires.
        if fr_passport_ok(raw_value) or fr_passport_ok(_passport_normalized(raw_value)):
            return None
        return "invalid_passport_shape"

    if entity_type == "IP_ADDRESS":
        start = int(result.start)
        end = int(result.end)
        if _ip_match_is_substring_of_larger_token(source_text, start, end):
            return "invalid_ip_substring"
        # Fail-closed: phrase / incomplete / overlong spans must not stay.
        if not ip_address_ok(raw_value):
            return "invalid_ip_address"
        return None

    if entity_type == "PHONE_NUMBER":
        if not phone_ok(raw_value):
            return "invalid_phone_shape"
        return None

    if entity_type == "EMAIL_ADDRESS":
        # Spelled-out / non-@ spans must not stay as EMAIL (spelled-email dual signal).
        if _looks_email(raw_value) and _EMAIL_SHAPE_RE.fullmatch(raw_value.strip()) is None:
            return "invalid_email_shape"
        if not _looks_email(raw_value):
            return "invalid_email_shape"
        return None

    return None


def plausibility_drop_reason(source_text: str, result: RecognizerResult) -> str | None:
    """Return a merge drop reason, or None when the detection should be kept."""
    entity_type = str(result.entity_type)
    if entity_type in _CONTEXTUAL_SHAPE_ENTITIES:
        return guard_contextual(source_text, result)
    if entity_type in _STRUCTURED_GUARD_ENTITIES:
        return guard_structured(source_text, result)
    return None
