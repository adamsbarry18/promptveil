from __future__ import annotations

from typing import Any, Protocol

import spacy
from presidio_analyzer import AnalyzerEngine, EntityRecognizer, RecognizerResult
from presidio_analyzer.nlp_engine import NlpEngineProvider, SpacyNlpEngine
from presidio_analyzer.recognizer_registry import RecognizerRegistryProvider

from core.logger import get_logger
from domain.shield.contract import (
    ENTITY_VALID_LANGUAGES,
    get_shield_nlp_configuration,
    get_shield_recognizer_registry_configuration,
)
from domain.shield.core.model_bootstrap import spacy_models_missing
from domain.shield.scanners.entity_calibration import span_entities
from domain.shield.scanners.privacy_filter_typer import (
    PRIVACY_FILTER_NATIVE_CUTOFF,
    SPAN_RECOGNIZER_PREFIX,
)
from domain.shield.scanners.span_detector import SpanDetector

SPACY_NLP_RECOGNIZER_NAME = "SpacyRecognizer"


def privacy_filter_request_threshold() -> float:
    """HTTP detect floor for Privacy Filter.

    This is the detector native cutoff. It does not read the calibration
    artifact and is not a min of per-entity ``threshold_for`` slots.
    """
    return PRIVACY_FILTER_NATIVE_CUTOFF


class SpanRecognizer(EntityRecognizer):
    """Presidio recognizer backed by an injected ``SpanDetector``.

    Privacy Filter scores are already probabilities. Fit skips these
    recognizers (identity omit). Runtime still applies ``calibrate_score`` and
    ``threshold_for`` per entity. A packaged seed may still carry a leftover
    Platt until the next promote.
    """

    name: str

    def __init__(
        self,
        *,
        detector: SpanDetector,
        name: str,
        supported_language: str,
        supported_entities: list[str],
    ) -> None:
        self._detector = detector
        super().__init__(
            supported_entities=supported_entities,
            name=name,
            supported_language=supported_language,
        )

    def load(self) -> None:
        return None

    def analyze(
        self,
        text: str,
        entities: list[str],
        nlp_artifacts: Any = None,
    ) -> list[RecognizerResult]:
        _ = nlp_artifacts
        allowed = span_entities()
        filtered = [entity for entity in entities if entity in allowed]
        if not filtered:
            return []
        threshold = privacy_filter_request_threshold()
        batches = self._detector.detect([text], threshold)
        if len(batches) != 1:
            raise RuntimeError(
                f"SpanDetector returned {len(batches)} batch rows for a single text"
            )
        results: list[RecognizerResult] = []
        for span in batches[0]:
            if span.label not in filtered:
                continue
            results.append(
                RecognizerResult(
                    entity_type=span.label,
                    start=span.start,
                    end=span.end,
                    score=span.score,
                )
            )
        return results


def drop_spacy_recognizers(registry: Any) -> None:
    """Remove Presidio's NLP recognizer. spaCy is tokenizer/lemmatizer only."""
    registry.remove_recognizer(SPACY_NLP_RECOGNIZER_NAME)


class _BlankSpacyNlpEngine(SpacyNlpEngine):
    """Tokenizer-only fallback using ``spacy.blank`` when sm models are not installed."""

    def __init__(self, languages: list[str]) -> None:
        models = [{"lang_code": lang, "model_name": lang} for lang in languages]
        super().__init__(models=models)
        self._languages = languages

    def load(self) -> None:
        self.nlp = {lang: spacy.blank(lang) for lang in self._languages}  # type: ignore[assignment]

    def get_supported_entities(self) -> list[str]:
        return []


def spacy_models_ready() -> bool:
    """Return True when configured spaCy models are installed locally."""
    nlp_configuration = get_shield_nlp_configuration()
    return not spacy_models_missing(nlp_configuration)


def create_shield_nlp_stack() -> tuple[Any, Any]:
    """Build the shield NLP engine and recognizer registry.

    Uses installed spaCy models when available, otherwise falls back gracefully
    to ``spacy.blank`` (tokenizer-only) so pattern-based and span-detector
    recognizers work out of the box without downloading model packages.
    """
    nlp_configuration = get_shield_nlp_configuration()
    missing_spacy_models = spacy_models_missing(nlp_configuration)
    if missing_spacy_models:
        logger = get_logger("shield.entity")
        logger.warning(
            "spaCy model(s) missing (%s); using tokenizer-only blank spaCy fallback. "
            "Run `uv run python scripts/download_models.py` to install full models.",
            ", ".join(missing_spacy_models),
        )
        nlp_engine: Any = _BlankSpacyNlpEngine(ENTITY_VALID_LANGUAGES)
        nlp_engine.load()
    else:
        nlp_engine_provider = NlpEngineProvider(
            nlp_configuration=nlp_configuration,
        )
        try:
            nlp_engine = nlp_engine_provider.create_engine()
        except SystemExit as exc:
            exit_code = int(exc.code) if isinstance(exc.code, int) else 1
            raise RuntimeError(
                "Failed to initialize shield NLP engine because a spaCy model download was "
                f"attempted at runtime and exited with code {exit_code}. "
                "Provision shield models ahead of runtime with "
                "`uv run python scripts/download_models.py`."
            ) from exc

    registry_provider = RecognizerRegistryProvider(
        registry_configuration=get_shield_recognizer_registry_configuration(),
        nlp_engine=nlp_engine,
    )
    registry = registry_provider.create_recognizer_registry()
    drop_spacy_recognizers(registry)
    return nlp_engine, registry


class EntityScannerResources:
    """Shared entity-scanner resources: tokenizer/lemmatizer NLP engine and analyzer."""

    def __init__(self, detector: SpanDetector) -> None:
        self._logger = get_logger("shield.entity")
        self.nlp_engine, self.recognizer_registry = create_shield_nlp_stack()
        self._register_span_recognizers(self.recognizer_registry, detector)

        self.analyzer = AnalyzerEngine(
            nlp_engine=self.nlp_engine,
            supported_languages=ENTITY_VALID_LANGUAGES,
            registry=self.recognizer_registry,
        )

    def _register_span_recognizers(self, registry: Any, detector: SpanDetector) -> None:
        entities = span_entities()
        request_threshold = privacy_filter_request_threshold()
        for language in ENTITY_VALID_LANGUAGES:
            recognizer = SpanRecognizer(
                detector=detector,
                name=f"{SPAN_RECOGNIZER_PREFIX}_{language}",
                supported_language=language,
                supported_entities=sorted(entities),
            )
            registry.add_recognizer(recognizer)

        self._logger.info(
            "entity.span_enabled: entities=%s request_threshold=%s languages=%s",
            ",".join(sorted(entities)),
            request_threshold,
            ",".join(ENTITY_VALID_LANGUAGES),
        )


class EntityScannerResourcesLike(Protocol):
    recognizer_registry: Any
    nlp_engine: Any
    analyzer: AnalyzerEngine
