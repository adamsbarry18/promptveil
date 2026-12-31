from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from core.logger import get_logger

logger = get_logger("shield.sources.source_classifier")
_python_magic_warning_lock = Lock()
_python_magic_missing_warning_emitted = False

PDF_MIME_TYPES = frozenset({"application/pdf", "application/x-pdf"})
XLSX_MIME_TYPES = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-excel.sheet.macroenabled.12",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.template",
    }
)
DOCX_MIME_TYPES = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
)
IMAGE_MIME_TYPES = frozenset(
    {
        "image/png",
        "image/jpeg",
        "image/jpg",
        "image/webp",
    }
)
TEXT_MIME_TYPES = frozenset(
    {
        "text/plain",
        "text/markdown",
        "text/csv",
        "text/tab-separated-values",
        "application/csv",
        "application/json",
        "application/ld+json",
        "application/xml",
        "text/xml",
    }
)

XLSX_EXTENSIONS = frozenset({".xlsx", ".xlsm", ".xltx"})
DOCX_EXTENSIONS = frozenset({".docx"})
IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
TEXT_EXTENSIONS = frozenset(
    {
        ".txt",
        ".md",
        ".markdown",
        ".csv",
        ".tsv",
        ".json",
        ".jsonl",
        ".xml",
        ".log",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".env",
        ".cfg",
        ".conf",
        ".sql",
        ".py",
        ".js",
        ".ts",
        ".jsx",
        ".tsx",
        ".html",
        ".htm",
        ".css",
        ".sh",
        ".properties",
    }
)

ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"
WEBP_SIGNATURE_PREFIX = b"RIFF"
WEBP_SIGNATURE_SUFFIX = b"WEBP"
UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")


@dataclass(frozen=True)
class FileClassification:
    file_kind: str
    mime_type: str


def classify_file_bytes(*, file_name: str, file_bytes: bytes) -> FileClassification:
    """Classify upload type from content bytes (python-magic first, signatures as fallback)."""
    if not file_bytes:
        raise ValueError("Uploaded file is empty")

    detected_mime = detect_mime_type(file_bytes)
    file_basename = Path(file_name or "").name.lower()
    extension = Path(file_name or "").suffix.lower()
    is_env_dotfile = file_basename == ".env" or file_basename.startswith(".env.")

    if detected_mime in PDF_MIME_TYPES:
        return FileClassification(file_kind="pdf", mime_type=detected_mime)
    if detected_mime in XLSX_MIME_TYPES:
        return FileClassification(file_kind="xlsx", mime_type=detected_mime)
    if detected_mime in DOCX_MIME_TYPES:
        return FileClassification(file_kind="docx", mime_type=detected_mime)
    if detected_mime in IMAGE_MIME_TYPES:
        return FileClassification(file_kind="image", mime_type=detected_mime)

    # Fallbacks for runtimes where libmagic is unavailable or returns a generic type.
    if file_bytes.startswith(b"%PDF-"):
        return FileClassification(file_kind="pdf", mime_type="application/pdf")
    if _is_ooxml_zip(file_bytes) and extension in XLSX_EXTENSIONS:
        return FileClassification(file_kind="xlsx", mime_type="application/zip")
    if _is_ooxml_zip(file_bytes) and extension in DOCX_EXTENSIONS:
        return FileClassification(
            file_kind="docx",
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    image_mime = _detect_image_mime_from_signature(file_bytes)
    if image_mime and (extension in IMAGE_EXTENSIONS or not extension):
        return FileClassification(file_kind="image", mime_type=image_mime)

    if (detected_mime in TEXT_MIME_TYPES or detected_mime.startswith("text/")) and (
        extension in TEXT_EXTENSIONS or is_env_dotfile or not extension
    ):
        return FileClassification(file_kind="text", mime_type=detected_mime)

    if (extension in TEXT_EXTENSIONS or is_env_dotfile) and _looks_like_text(file_bytes):
        return FileClassification(file_kind="text", mime_type="text/plain")

    raise ValueError(f"Unsupported file content type '{detected_mime}'")


def detect_mime_type(file_bytes: bytes) -> str:
    """Detect MIME type with python-magic and safe fallbacks."""
    sample = file_bytes[:4096]
    if not sample:
        return "application/octet-stream"

    try:
        import magic
    except ModuleNotFoundError:
        _warn_python_magic_missing_once()
        return _detect_mime_type_fallback(sample)

    try:
        detected = str(magic.from_buffer(sample, mime=True) or "").strip().lower()
    except Exception as exc:
        logger.warning(
            "source_classifier.mime_detection_failed: detector=python_magic fallback=signature error=%s",
            exc,
        )
        return _detect_mime_type_fallback(sample)

    if not detected:
        return _detect_mime_type_fallback(sample)
    return detected


def _detect_mime_type_fallback(sample: bytes) -> str:
    if sample.startswith(b"%PDF-"):
        return "application/pdf"

    image_mime = _detect_image_mime_from_signature(sample)
    if image_mime:
        return image_mime

    if _is_ooxml_zip(sample):
        return "application/zip"

    if _looks_like_text(sample):
        return "text/plain"

    return "application/octet-stream"


def _warn_python_magic_missing_once() -> None:
    global _python_magic_missing_warning_emitted
    if _python_magic_missing_warning_emitted:
        return

    with _python_magic_warning_lock:
        if _python_magic_missing_warning_emitted:
            return
        logger.warning(
            "source_classifier.mime_detector_unavailable: detector=python_magic fallback=signature"
        )
        _python_magic_missing_warning_emitted = True


def _detect_image_mime_from_signature(sample: bytes) -> str | None:
    if sample.startswith(PNG_SIGNATURE):
        return "image/png"
    if sample.startswith(JPEG_SIGNATURE):
        return "image/jpeg"
    if (
        sample.startswith(WEBP_SIGNATURE_PREFIX)
        and len(sample) > 12
        and sample[8:12] == WEBP_SIGNATURE_SUFFIX
    ):
        return "image/webp"
    return None


def _is_ooxml_zip(sample: bytes) -> bool:
    return any(sample.startswith(signature) for signature in ZIP_SIGNATURES)


def _looks_like_text(sample: bytes) -> bool:
    if not sample:
        return True

    if sample.startswith(UTF16_BOMS):
        try:
            sample.decode("utf-16")
            return True
        except UnicodeDecodeError:
            return False

    if b"\x00" in sample:
        return False

    try:
        sample.decode("utf-8")
        return True
    except UnicodeDecodeError:
        pass

    control_bytes = sum(
        1
        for byte in sample
        if byte < 32 and byte not in {9, 10, 13}
    )
    return (control_bytes / len(sample)) < 0.05
