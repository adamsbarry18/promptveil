"""OCR-facing PDF render, page blackout, and raster replace primitives."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from io import BytesIO
from typing import Any

from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    NameObject,
)

from core.cancellation import CancellationError
from core.subprocesses import run_cancellable_process
from domain.shield.config import get_shield_bundle


def blackout_page(*, page: Any, writer: PdfWriter) -> bool:
    """Replace page contents with a full-page black rectangle and drop annotations."""
    try:
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
    except CancellationError:
        raise
    except Exception:
        return False

    blackout_stream = DecodedStreamObject()
    blackout_stream.set_data(f"q 0 0 0 rg 0 0 {width} {height} re f Q".encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(blackout_stream)
    clear_page_annotations(page=page)
    return True


def clear_page_annotations(*, page: Any) -> bool:
    """Drop every annotation on a page that is being blacked out or replaced by a raster.

    When a page is replaced by a redacted raster or fully blacked out, the
    original interactive annotations (links, form widgets, popups, ...) would
    otherwise float over the pixels at their former coordinates and keep
    leaking their targets (e.g. ``mailto:`` URIs) on hover/click.
    """
    annots = page.get("/Annots")
    if annots is None:
        return False
    try:
        had_annotations = bool(annots)
    except CancellationError:
        raise
    except Exception:
        had_annotations = True
    page[NameObject("/Annots")] = ArrayObject()
    return had_annotations


def _pdf_bytes_for_page_render(*, pdf_bytes: bytes, page_number: int) -> bytes | None:
    """Extract one page and drop annotations before rasterizing."""
    try:
        reader = PdfReader(BytesIO(pdf_bytes))
        page_index = page_number - 1
        if page_index < 0 or page_index >= len(reader.pages):
            return None

        single_page_writer = PdfWriter()
        single_page_writer.add_page(reader.pages[page_index])
        clear_page_annotations(page=single_page_writer.pages[0])
        output = BytesIO()
        single_page_writer.write(output)
        return output.getvalue()
    except CancellationError:
        raise
    except Exception:
        return None


def render_pdf_page_to_png(*, pdf_bytes: bytes, page_number: int, dpi: int = 220) -> bytes | None:
    """Render one PDF page to PNG bytes using available system tools."""
    page_pdf_bytes = _pdf_bytes_for_page_render(pdf_bytes=pdf_bytes, page_number=page_number)
    if page_pdf_bytes is None:
        return None

    resource_limits = get_shield_bundle().resource_limits
    render_timeout_seconds = resource_limits.pdf_render_timeout_seconds
    pdftoppm_path = shutil.which("pdftoppm")
    if pdftoppm_path:
        with tempfile.TemporaryDirectory() as tmp_dir:
            pdf_path = f"{tmp_dir}/input.pdf"
            output_prefix = f"{tmp_dir}/page"
            with open(pdf_path, "wb") as stream:
                stream.write(page_pdf_bytes)

            try:
                process = run_cancellable_process(
                    [
                        pdftoppm_path,
                        "-f",
                        "1",
                        "-l",
                        "1",
                        "-singlefile",
                        "-png",
                        "-r",
                        str(int(dpi)),
                        pdf_path,
                        output_prefix,
                    ],
                    timeout_seconds=render_timeout_seconds,
                )
            except subprocess.TimeoutExpired:
                return None
            if process.returncode != 0:
                return None

            output_path = f"{output_prefix}.png"
            return _read_bounded_render(output_path)

    # macOS local fallback used when pdftoppm is unavailable.
    sips_path = shutil.which("sips")
    if not sips_path:
        return None

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            page_pdf_path = f"{tmp_dir}/single_page.pdf"
            output_path = f"{tmp_dir}/page.png"
            with open(page_pdf_path, "wb") as stream:
                stream.write(page_pdf_bytes)

            try:
                process = run_cancellable_process(
                    [sips_path, "-s", "format", "png", page_pdf_path, "--out", output_path],
                    timeout_seconds=render_timeout_seconds,
                )
            except subprocess.TimeoutExpired:
                return None
            if process.returncode != 0:
                return None
            return _read_bounded_render(output_path)
    except CancellationError:
        raise
    except Exception:
        return None


def _read_bounded_render(path: str) -> bytes | None:
    max_pdf_image_bytes = get_shield_bundle().resource_limits.max_pdf_image_bytes
    try:
        with open(path, "rb") as stream:
            data = stream.read(max_pdf_image_bytes + 1)
    except OSError:
        return None
    if len(data) > max_pdf_image_bytes:
        return None
    return data


def replace_page_with_image(
    *,
    page: Any,
    writer: PdfWriter,
    image_bytes: bytes,
) -> bool:
    """Replace a PDF page with one raster image."""
    try:
        from PIL import Image
    except ModuleNotFoundError:
        return False

    try:
        with Image.open(BytesIO(image_bytes)) as image:
            rendered = image.convert("RGB")
            image_pdf = BytesIO()
            rendered.save(image_pdf, format="PDF", resolution=300.0)

        image_reader = PdfReader(BytesIO(image_pdf.getvalue()))
        if not image_reader.pages:
            return False
        image_page = image_reader.pages[0]

        target_width = float(page.mediabox.width)
        target_height = float(page.mediabox.height)
        source_width = float(image_page.mediabox.width)
        source_height = float(image_page.mediabox.height)
        if source_width <= 0 or source_height <= 0 or target_width <= 0 or target_height <= 0:
            return False

        # Remove original page text first; then draw the redacted raster page.
        if not blackout_page(page=page, writer=writer):
            return False
        transform = Transformation().scale(target_width / source_width, target_height / source_height)
        page.merge_transformed_page(image_page, transform)
        return True
    except CancellationError:
        raise
    except Exception:
        return False
