from __future__ import annotations

import json
from typing import Any, TypeGuard

from fastapi import Request, UploadFile
from pydantic import ValidationError
from starlette.datastructures import UploadFile as StarletteUploadFile

from domain.shield.errors import ShieldRequestError
from domain.shield.schemas import AnalyzePayload, OcrInput, ReadableUploadedFile, ScanProfile


def _is_readable_uploaded_file(item: object) -> TypeGuard[ReadableUploadedFile]:
    return isinstance(item, (UploadFile, StarletteUploadFile))


def parse_scan_profile_json(scan_profile_json: str) -> ScanProfile:
    """Parse a ScanProfile from a JSON-encoded object."""
    try:
        raw_profile = json.loads(scan_profile_json)
    except json.JSONDecodeError as exc:
        raise ShieldRequestError(
            f"Invalid scan_profile JSON: {exc}",
            code="invalid_scan_profile_json",
            status_code=400,
        ) from exc

    if not isinstance(raw_profile, dict):
        raise ShieldRequestError(
            "scan_profile_json must encode a JSON object",
            code="invalid_scan_profile_json",
            status_code=400,
        )

    try:
        return ScanProfile.model_validate(raw_profile)
    except ValidationError as exc:
        raise ShieldRequestError(
            f"Invalid scan_profile payload: {exc}",
            code="invalid_scan_profile_payload",
            status_code=400,
        ) from exc


def parse_json_object(raw_value: Any, field_name: str, *, code: str) -> dict[str, Any]:
    if raw_value is None or raw_value == "":
        return {}

    if isinstance(raw_value, dict):
        return raw_value

    if not isinstance(raw_value, str):
        raise ShieldRequestError(
            f"{field_name} must be a JSON object",
            code=code,
            status_code=400,
        )

    try:
        parsed = json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise ShieldRequestError(
            f"Invalid {field_name}: {exc}",
            code=code,
            status_code=400,
        ) from exc

    if not isinstance(parsed, dict):
        raise ShieldRequestError(
            f"{field_name} must be a JSON object",
            code=code,
            status_code=400,
        )

    return parsed


def parse_ocr_inputs_json(raw_value: Any) -> list[OcrInput]:
    if raw_value is None or raw_value == "":
        return []

    if not isinstance(raw_value, str):
        raise ShieldRequestError(
            "ocr_inputs_json must be a JSON array",
            code="invalid_ocr_inputs_json",
            status_code=400,
        )

    try:
        parsed = json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise ShieldRequestError(
            f"Invalid ocr_inputs_json: {exc}",
            code="invalid_ocr_inputs_json",
            status_code=400,
        ) from exc

    if not isinstance(parsed, list):
        raise ShieldRequestError(
            "ocr_inputs_json must be a JSON array",
            code="invalid_ocr_inputs_json",
            status_code=400,
        )

    try:
        return [OcrInput.model_validate(item) for item in parsed]
    except ValidationError as exc:
        raise ShieldRequestError(
            f"Invalid OCR input payload: {exc}",
            code="invalid_ocr_inputs_payload",
            status_code=400,
        ) from exc


async def parse_files_payload(request: Request) -> AnalyzePayload:
    content_type = (request.headers.get("content-type") or "").lower()

    if "application/json" in content_type:
        raw_payload = await request.json()
        if not isinstance(raw_payload, dict):
            raise ShieldRequestError(
                "JSON payload must be an object",
                code="invalid_payload",
                status_code=400,
            )
        scan_profile = raw_payload.get("scan_profile")
        if not isinstance(scan_profile, dict):
            raise ShieldRequestError(
                "scan_profile must be an object",
                code="invalid_scan_profile_payload",
                status_code=400,
            )
        ocr_inputs = raw_payload.get("ocr_inputs", [])
        if not isinstance(ocr_inputs, list):
            raise ShieldRequestError(
                "ocr_inputs must be an array",
                code="invalid_ocr_inputs_payload",
                status_code=400,
            )

        try:
            parsed_profile = ScanProfile.model_validate(scan_profile)
            parsed_ocr_inputs = [OcrInput.model_validate(item) for item in ocr_inputs]
        except ValidationError as exc:
            raise ShieldRequestError(
                f"Invalid payload: {exc}",
                code="invalid_payload",
                status_code=400,
            ) from exc

        return AnalyzePayload(
            scan_profile=parsed_profile,
            request_meta=parse_json_object(
                raw_payload.get("request_meta"),
                "request_meta",
                code="invalid_request_meta",
            ),
            ocr_inputs=parsed_ocr_inputs,
            files=[],
        )

    form = await request.form()
    scan_profile_json = form.get("scan_profile_json")
    if not isinstance(scan_profile_json, str) or not scan_profile_json.strip():
        raise ShieldRequestError(
            "scan_profile_json is required for multipart/form-data requests",
            code="invalid_payload",
            status_code=400,
        )

    request_meta = parse_json_object(
        form.get("request_meta_json"),
        "request_meta_json",
        code="invalid_request_meta",
    )

    ocr_inputs = parse_ocr_inputs_json(form.get("ocr_inputs_json"))
    files = [item for item in form.getlist("files") if _is_readable_uploaded_file(item)]

    return AnalyzePayload(
        scan_profile=parse_scan_profile_json(scan_profile_json),
        request_meta=request_meta,
        ocr_inputs=ocr_inputs,
        files=files,
    )
