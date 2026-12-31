"""Type a Privacy Filter span onto a catalog wire id.

PF labels are detector names. Catalog ids are wire names. Typing inspects the
detected span only (not the full text). ``account_number`` always maps to
``ACCOUNT_NUMBER``. ``private_url`` is ``IP_ADDRESS`` when the span is an IP,
otherwise ``URL``.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Final

from domain.shield.validators import ip_address_ok


class PrivacyFilterLabel(StrEnum):
    """Exhaustive Privacy Filter detector labels. Unknown values raise."""

    PRIVATE_PERSON = "private_person"
    PRIVATE_ADDRESS = "private_address"
    PRIVATE_EMAIL = "private_email"
    PRIVATE_PHONE = "private_phone"
    PRIVATE_URL = "private_url"
    PRIVATE_DATE = "private_date"
    ACCOUNT_NUMBER = "account_number"
    SECRET = "secret"


PRIVACY_FILTER_REQUEST_LABELS: Final[tuple[str, ...]] = tuple(
    label.value for label in PrivacyFilterLabel
)

# Wire ids the remote detector may emit (entity.span.entities).
PRIVACY_FILTER_WIRE_IDS: Final[frozenset[str]] = frozenset(
    {
        "ACCOUNT_NUMBER",
        "DATE_TIME",
        "EMAIL_ADDRESS",
        "IP_ADDRESS",
        "LOCATION",
        "PERSON",
        "PHONE_NUMBER",
        "SECRET",
        "URL",
    }
)

# Decode / API prior. Not a generic span-family law.
PRIVACY_FILTER_NATIVE_CUTOFF: Final[float] = 0.5

# Shared with SpanRecognizer registration and fit skip (prefix match).
SPAN_RECOGNIZER_PREFIX: Final[str] = "SpanRecognizer"


def is_privacy_filter_recognizer(name: str) -> bool:
    """True when ``name`` is a Privacy Filter Presidio recognizer."""
    return name.startswith(SPAN_RECOGNIZER_PREFIX)


def pin_privacy_filter_thresholds(thresholds: Mapping[str, float]) -> dict[str, float]:
    """Overwrite present PF wire-id slots with the native cutoff. Does not add keys."""
    pinned = dict(thresholds)
    for entity in PRIVACY_FILTER_WIRE_IDS:
        if entity in pinned:
            pinned[entity] = PRIVACY_FILTER_NATIVE_CUTOFF
    return pinned

_ONE_TO_ONE: Final[dict[PrivacyFilterLabel, str]] = {
    PrivacyFilterLabel.PRIVATE_PERSON: "PERSON",
    PrivacyFilterLabel.PRIVATE_ADDRESS: "LOCATION",
    PrivacyFilterLabel.PRIVATE_EMAIL: "EMAIL_ADDRESS",
    PrivacyFilterLabel.PRIVATE_PHONE: "PHONE_NUMBER",
    PrivacyFilterLabel.PRIVATE_DATE: "DATE_TIME",
    PrivacyFilterLabel.SECRET: "SECRET",
}


def type_privacy_filter_label(label: str, text: str) -> str:
    """Map one PF detector label + span text onto a catalog wire id."""
    try:
        parsed = PrivacyFilterLabel(label)
    except ValueError as exc:
        known = ", ".join(PRIVACY_FILTER_REQUEST_LABELS)
        raise ValueError(
            f"unknown privacy filter label {label!r}. Known: {known}"
        ) from exc

    match parsed:
        case PrivacyFilterLabel.PRIVATE_URL:
            return "IP_ADDRESS" if ip_address_ok(text) else "URL"
        case PrivacyFilterLabel.ACCOUNT_NUMBER:
            return "ACCOUNT_NUMBER"
        case (
            PrivacyFilterLabel.PRIVATE_PERSON
            | PrivacyFilterLabel.PRIVATE_ADDRESS
            | PrivacyFilterLabel.PRIVATE_EMAIL
            | PrivacyFilterLabel.PRIVATE_PHONE
            | PrivacyFilterLabel.PRIVATE_DATE
            | PrivacyFilterLabel.SECRET
        ):
            return _ONE_TO_ONE[parsed]
