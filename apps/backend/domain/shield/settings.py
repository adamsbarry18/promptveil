AI_PROCESSING_PROGRESS_START = 10
AI_PROCESSING_PROGRESS_END = 90
TEXT_UNIT_PROGRESS_MIN_INTERVAL_SECONDS = 0.35
FILE_ANALYSIS_ACTIVITY_INTERVAL_SECONDS = 20.0

# Text-unit scanning intentionally stops before the source window ends, leaving
# room for PDF redaction/OCR/packaging. Long post-scan work must report beyond
# that point or the extension appears stuck after the last page scan.
FILE_ANALYSIS_ACTIVITY_PROGRESS_RATIO = 0.98

UNIT_SOURCE_DISPLAY_NAMES: dict[str, tuple[str, str]] = {
    "prompt": ("prompt", "prompts"),
    "text_file": ("section", "sections"),
    "image_ocr": ("section", "sections"),
    "pdf_page": ("page", "pages"),
    "pdf_annotation": ("annotation", "annotations"),
    "pdf_image_ocr": ("section", "sections"),
    "xlsx_cell": ("cell", "cells"),
}

FILE_EXTRACTION_LABELS: dict[str, str] = {
    "image": "Reading text from image",
    "pdf": "Reading text from PDF",
    "xlsx": "Reading spreadsheet",
    "text": "Reading text file",
}

FILE_OUTPUT_LABELS: dict[str, str] = {
    "image": "Creating redacted image",
    "pdf": "Creating annotated PDF",
    "xlsx": "Creating sanitized spreadsheet",
    "text": "Creating sanitized text",
}
