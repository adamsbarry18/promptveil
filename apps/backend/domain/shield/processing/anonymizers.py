"""
Pluggable text anonymization strategies.

Each anonymizer takes detected spans and produces sanitized text.
New strategies (masking, hashing, pseudonymization, ...) can be added
by implementing the ``TextAnonymizer`` protocol and passing an instance
to the scanner or orchestration layer.
"""

from __future__ import annotations

import hashlib
import re
from typing import Protocol

from domain.shield.scanners.base import ScanDetection

PLACEHOLDER_PATTERN = re.compile(r"<+\s*[A-Z][A-Z0-9_:-]*\s*>+", re.IGNORECASE)
LOW_PRIORITY_ENTITIES = frozenset({"PERSON", "LOCATION"})
HIGH_PRIORITY_ENTITIES = frozenset(
    {
        "EMAIL_ADDRESS",
        "PHONE_NUMBER",
        "IBAN_CODE",
        "CREDIT_CARD",
        "ACCOUNT_NUMBER",
        "SECRET",
        "US_PASSPORT",
        "FR_PASSPORT",
        "FR_ID_CARD",
        "FR_NIR",
        "UK_NHS",
        "IP_ADDRESS",
        "URL",
    }
)
IDENTIFIER_PRIORITY_ENTITIES = frozenset(
    {
        "ACCOUNT_NUMBER",
        "FR_NIR",
        "UK_NHS",
        "FR_PASSPORT",
        "US_PASSPORT",
        "FR_ID_CARD",
        "CREDIT_CARD",
        "IBAN_CODE",
    }
)


class TextAnonymizer(Protocol):
    """Strategy for replacing detected spans in text."""

    def anonymize(self, text: str, detections: list[ScanDetection]) -> str: ...


class DetectionNormalizer:
    """Resolve overlapping detections and protect existing placeholders."""

    def normalize(
        self,
        text: str,
        detections: list[ScanDetection],
        *,
        protect_placeholders: bool = True,
    ) -> list[ScanDetection]:
        merged = self.merge_overlaps(detections)
        if not protect_placeholders:
            return merged

        return self.filter_placeholders(text, merged)

    def filter_placeholders(
        self,
        text: str,
        detections: list[ScanDetection],
    ) -> list[ScanDetection]:
        """Remove invalid spans and detections overlapping existing placeholders."""

        placeholder_spans = [
            (match.start(), match.end()) for match in PLACEHOLDER_PATTERN.finditer(text)
        ]
        if not placeholder_spans:
            return [detection for detection in detections if int(detection.end) > int(detection.start)]
        return [
            detection
            for detection in detections
            if not self._overlaps_any(
                int(detection.start),
                int(detection.end),
                placeholder_spans,
            )
        ]

    def merge_overlaps(self, detections: list[ScanDetection]) -> list[ScanDetection]:
        if not detections:
            return []

        sorted_detections = sorted(
            detections,
            key=lambda detection: (
                int(detection.start),
                -(int(detection.end) - int(detection.start)),
            ),
        )
        merged: list[ScanDetection] = []
        current = sorted_detections[0]
        for candidate in sorted_detections[1:]:
            if int(candidate.start) < int(current.end):
                current = self._preferred(current, candidate)
                continue
            merged.append(current)
            current = candidate
        merged.append(current)
        return merged

    def _preferred(self, current: ScanDetection, candidate: ScanDetection) -> ScanDetection:
        same_span = (
            int(current.start) == int(candidate.start)
            and int(current.end) == int(candidate.end)
        )
        current_entity = str(current.entity or "")
        candidate_entity = str(candidate.entity or "")
        entities = {current_entity, candidate_entity}
        if same_span and entities == {"FR_NIR", "CREDIT_CARD"}:
            # In the production entity path, FR_NIR detections have already
            # passed the NIR checksum guard. A NIR can also pass Luhn, which
            # gives Presidio's CREDIT_CARD result a higher raw score even though
            # FR_NIR is the more specific type.
            return current if current_entity == "FR_NIR" else candidate

        current_priority = self.priority(current)
        candidate_priority = self.priority(candidate)
        if candidate_priority != current_priority:
            return candidate if candidate_priority > current_priority else current
        if float(candidate.score) != float(current.score):
            return candidate if float(candidate.score) > float(current.score) else current
        current_length = int(current.end) - int(current.start)
        candidate_length = int(candidate.end) - int(candidate.start)
        return candidate if candidate_length > current_length else current

    def priority(self, detection: ScanDetection) -> int:
        entity = str(detection.entity or "")
        if entity in IDENTIFIER_PRIORITY_ENTITIES:
            return 4
        if entity in HIGH_PRIORITY_ENTITIES:
            return 3
        if entity in LOW_PRIORITY_ENTITIES:
            return 1
        return 2

    def _overlaps_any(
        self,
        start: int,
        end: int,
        spans: list[tuple[int, int]],
    ) -> bool:
        if end <= start:
            return True
        return any(end > span_start and start < span_end for span_start, span_end in spans)


class PlaceholderAnonymizer:
    """Replace each detected span with ``<ENTITY_TYPE>``."""

    def anonymize(self, text: str, detections: list[ScanDetection]) -> str:
        if not detections:
            return text
        parts: list[str] = []
        cursor = 0
        for detection in detection_normalizer.normalize(text, detections):
            start = max(0, detection.start)
            end = min(len(text), detection.end)
            if end <= start or start < cursor:
                continue
            parts.append(text[cursor:start])
            parts.append(f"<{detection.entity}>")
            cursor = end
        parts.append(text[cursor:])
        return "".join(parts)


class MaskAnonymizer:
    """Replace detected characters with a fixed mask character."""

    def __init__(self, mask_char: str = "*") -> None:
        self._mask_char = mask_char

    def anonymize(self, text: str, detections: list[ScanDetection]) -> str:
        if not detections:
            return text
        chars = list(text)
        for detection in detection_normalizer.normalize(text, detections):
            start = max(0, detection.start)
            end = min(len(chars), detection.end)
            for i in range(start, end):
                if not chars[i].isspace():
                    chars[i] = self._mask_char
        return "".join(chars)


class HashAnonymizer:
    """
    Replace detected spans with a deterministic hash.

    Same input text always produces the same token, enabling consistent
    pseudonymization across documents while preventing reversal.
    """

    def __init__(self, *, prefix: str = "ANON", hash_length: int = 8, salt: str = "") -> None:
        self._prefix = prefix
        self._hash_length = hash_length
        self._salt = salt

    def anonymize(self, text: str, detections: list[ScanDetection]) -> str:
        if not detections:
            return text
        parts: list[str] = []
        cursor = 0
        for detection in detection_normalizer.normalize(text, detections):
            start = max(0, detection.start)
            end = min(len(text), detection.end)
            if end <= start or start < cursor:
                continue
            parts.append(text[cursor:start])
            original = text[start:end]
            token = self._hash_token(original, detection.entity)
            parts.append(token)
            cursor = end
        parts.append(text[cursor:])
        return "".join(parts)

    def _hash_token(self, value: str, entity: str) -> str:
        digest = hashlib.sha256(f"{self._salt}{entity}:{value}".encode()).hexdigest()
        return f"<{self._prefix}_{entity}_{digest[:self._hash_length]}>"


# Default instances used throughout the shield.
detection_normalizer = DetectionNormalizer()
default_anonymizer: TextAnonymizer = PlaceholderAnonymizer()
