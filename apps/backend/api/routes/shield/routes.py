from __future__ import annotations

import asyncio
import json
from collections.abc import Callable

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from pypdf.errors import PdfReadError

from api.routes.shield.errors import raise_http_for_internal_error, raise_http_for_request_error
from api.routes.shield.policy_evaluator import (
    build_scan_profile_from_policies,
    evaluate_policy_decision,
)
from api.routes.shield.request_parsing import (
    _is_readable_uploaded_file,
    parse_json_object,
    parse_ocr_inputs_json,
    parse_scan_profile_json,
)
from api.routes.shield.schemas import (
    PolicyRule,
    PromptShieldRequest,
    ShieldAnalysisResponse,
)
from core.logger import get_logger
from core.sse import ProgressEvent
from core.sse_stream import pipeline_streaming_response
from domain.shield.config import get_shield_bundle, served_entities
from domain.shield.errors import ShieldRequestError, coerce_shield_request_error
from domain.shield.schemas import AnalyzePayload, PromptAnalysisRequest, ScanProfile
from domain.shield.service import (
    analyze_files_payload as run_shield_files_analysis,
)
from domain.shield.service import (
    analyze_prompt_request as run_shield_prompt_analysis,
)

router = APIRouter()
logger = get_logger("privaprompt.routes.shield")


def _active_engine_mode(request: Request) -> str:
    onnx_enabled = bool(getattr(request.app.state, "onnx_enabled", False))
    return "presidio+onnx" if onnx_enabled else "presidio"


def _allowed_entity_set() -> set[str]:
    try:
        return set(served_entities(get_shield_bundle()))
    except Exception:
        return set()


def _parse_policies_json(raw_value: object) -> list[PolicyRule] | None:
    if raw_value is None or raw_value == "":
        return None
    if isinstance(raw_value, list):
        try:
            return [PolicyRule.model_validate(item) for item in raw_value]
        except ValidationError as exc:
            raise ShieldRequestError(
                f"Invalid policies payload: {exc}",
                code="invalid_policies_payload",
                status_code=400,
            ) from exc
    if not isinstance(raw_value, str):
        raise ShieldRequestError(
            "policies_json must be a JSON array",
            code="invalid_policies_json",
            status_code=400,
        )
    try:
        parsed = json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise ShieldRequestError(
            f"Invalid policies JSON: {exc}",
            code="invalid_policies_json",
            status_code=400,
        ) from exc
    if not isinstance(parsed, list):
        raise ShieldRequestError(
            "policies_json must encode a JSON array",
            code="invalid_policies_json",
            status_code=400,
        )
    try:
        return [PolicyRule.model_validate(item) for item in parsed]
    except ValidationError as exc:
        raise ShieldRequestError(
            f"Invalid policies payload: {exc}",
            code="invalid_policies_payload",
            status_code=400,
        ) from exc


def _resolve_prompt_profile(payload: PromptShieldRequest) -> tuple[ScanProfile, list[PolicyRule] | None]:
    if payload.scan_profile is not None:
        return payload.scan_profile, payload.policies
    if payload.policies is not None:
        allowed = _allowed_entity_set() or None
        return build_scan_profile_from_policies(payload.policies, allowed_entities=allowed), payload.policies
    raise ShieldRequestError(
        "Either 'policies' or 'scan_profile' is required",
        code="missing_scan_profile",
        status_code=400,
    )


async def _parse_files_request(request: Request) -> tuple[AnalyzePayload, list[PolicyRule] | None]:
    content_type = (request.headers.get("content-type") or "").lower()

    if "application/json" in content_type:
        raw = await request.json()
        if not isinstance(raw, dict):
            raise ShieldRequestError(
                "JSON payload must be an object",
                code="invalid_payload",
                status_code=400,
            )
        policies = _parse_policies_json(raw.get("policies"))
        raw_profile = raw.get("scan_profile")
        if isinstance(raw_profile, dict):
            try:
                profile = ScanProfile.model_validate(raw_profile)
            except ValidationError as exc:
                raise ShieldRequestError(
                    f"Invalid scan_profile payload: {exc}",
                    code="invalid_scan_profile_payload",
                    status_code=400,
                ) from exc
        elif policies is not None:
            allowed = _allowed_entity_set() or None
            profile = build_scan_profile_from_policies(policies, allowed_entities=allowed)
        else:
            raise ShieldRequestError(
                "Either 'scan_profile' or 'policies' is required",
                code="missing_scan_profile",
                status_code=400,
            )
        ocr_raw = raw.get("ocr_inputs")
        ocr_inputs = parse_ocr_inputs_json(
            json.dumps(ocr_raw) if isinstance(ocr_raw, list) else ocr_raw
        )
        return (
            AnalyzePayload(
                scan_profile=profile,
                request_meta=parse_json_object(
                    raw.get("request_meta"),
                    "request_meta",
                    code="invalid_request_meta",
                ),
                ocr_inputs=ocr_inputs,
                files=[],
            ),
            policies,
        )

    form = await request.form()
    policies = _parse_policies_json(form.get("policies_json"))
    scan_profile_json = form.get("scan_profile_json")
    if isinstance(scan_profile_json, str) and scan_profile_json.strip():
        profile = parse_scan_profile_json(scan_profile_json)
    elif policies is not None:
        allowed = _allowed_entity_set() or None
        profile = build_scan_profile_from_policies(policies, allowed_entities=allowed)
    else:
        raise ShieldRequestError(
            "Either 'scan_profile_json' or 'policies_json' is required for multipart requests",
            code="missing_scan_profile",
            status_code=400,
        )

    request_meta = parse_json_object(
        form.get("request_meta_json") or form.get("request_meta"),
        "request_meta_json",
        code="invalid_request_meta",
    )
    ocr_inputs = parse_ocr_inputs_json(form.get("ocr_inputs_json"))
    files = [item for item in form.getlist("files") if _is_readable_uploaded_file(item)]
    single_file = form.get("file")
    if _is_readable_uploaded_file(single_file):
        files.append(single_file)

    return (
        AnalyzePayload(
            scan_profile=profile,
            request_meta=request_meta,
            ocr_inputs=ocr_inputs,
            files=files,
        ),
        policies,
    )


@router.post("/analyze-prompt", response_model=ShieldAnalysisResponse)
async def analyze_prompt(
    payload: PromptShieldRequest,
    request: Request,
) -> ShieldAnalysisResponse:
    """Analyze a text prompt against active policies (or raw ScanProfile)."""
    try:
        profile, policies = _resolve_prompt_profile(payload)
        analysis_response = run_shield_prompt_analysis(
            PromptAnalysisRequest(
                prompt=payload.prompt,
                request_meta=payload.request_meta,
                scan_profile=profile,
            )
        )
        return evaluate_policy_decision(
            response=analysis_response,
            policies=policies,
            source_text=payload.prompt,
            engine_mode=_active_engine_mode(request),
        )
    except ShieldRequestError as fe:
        raise_http_for_request_error(error=fe, context="prompt analysis validation", logger=logger)
    except ValueError as ve:
        raise_http_for_request_error(
            error=coerce_shield_request_error(ve, code="invalid_prompt_payload", status_code=400),
            context="prompt analysis validation",
            logger=logger,
        )
    except Exception as exc:
        raise_http_for_internal_error(error=exc, context="prompt analysis error", logger=logger)


@router.post("/analyze-prompt/stream")
async def analyze_prompt_stream(
    payload: PromptShieldRequest,
    request: Request,
) -> StreamingResponse:
    """Analyze a text prompt with SSE progress streaming."""
    profile, policies = _resolve_prompt_profile(payload)
    engine_mode = _active_engine_mode(request)
    prompt_req = PromptAnalysisRequest(
        prompt=payload.prompt,
        request_meta=payload.request_meta,
        scan_profile=profile,
    )

    def run_callable(emit_progress: Callable[[ProgressEvent], None]) -> ShieldAnalysisResponse:
        response_payload = run_shield_prompt_analysis(prompt_req, emit_progress=emit_progress)
        return evaluate_policy_decision(
            response=response_payload,
            policies=policies,
            source_text=payload.prompt,
            engine_mode=engine_mode,
        )

    return pipeline_streaming_response(request=request, run_callable=run_callable)


@router.post("/analyze-files", response_model=ShieldAnalysisResponse)
async def analyze_files(request: Request) -> ShieldAnalysisResponse:
    """Analyze uploaded files (PDF, XLSX, CSV, TXT, images OCR) and return redacted artifacts."""
    try:
        payload, policies = await _parse_files_request(request)
        response_payload = await run_shield_files_analysis(payload=payload)
        return evaluate_policy_decision(
            response=response_payload,
            policies=policies,
            engine_mode=_active_engine_mode(request),
        )
    except ShieldRequestError as fe:
        raise_http_for_request_error(error=fe, context="file analysis validation", logger=logger)
    except ValueError as ve:
        raise_http_for_request_error(
            error=coerce_shield_request_error(ve, code="invalid_request_payload", status_code=400),
            context="file analysis validation",
            logger=logger,
        )
    except PdfReadError as pe:
        raise_http_for_request_error(
            error=ShieldRequestError(
                f"Invalid PDF payload: {pe}",
                code="invalid_pdf_payload",
                status_code=400,
            ),
            context="file analysis pdf error",
            logger=logger,
        )
    except Exception as exc:
        raise_http_for_internal_error(error=exc, context="file analysis error", logger=logger)


@router.post("/analyze-files/stream")
async def analyze_files_stream(request: Request) -> StreamingResponse:
    """Analyze uploaded files with SSE progress streaming."""
    payload, policies = await _parse_files_request(request)
    engine_mode = _active_engine_mode(request)

    def run_callable(emit_progress: Callable[[ProgressEvent], None]) -> ShieldAnalysisResponse:
        response_payload = asyncio.run(
            run_shield_files_analysis(payload=payload, emit_progress=emit_progress)
        )
        return evaluate_policy_decision(
            response=response_payload,
            policies=policies,
            engine_mode=engine_mode,
        )

    return pipeline_streaming_response(request=request, run_callable=run_callable)
