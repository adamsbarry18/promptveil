"""Capture and compare raw Presidio scores on a frozen lemma-sensitive sample.

The snapshot records analyzer scores before calibration. Lemma changes move
these scores and silently invalidate calibrators keyed on the raw value.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from presidio_analyzer import AnalyzerEngine, RecognizerResult

from domain.shield.contract import ENTITY_VALID_LANGUAGES, get_shield_nlp_configuration
from domain.shield.fingerprint import engine_model_pins
from domain.shield.scanners.entity_resources import (
    SPACY_NLP_RECOGNIZER_NAME,
    create_shield_nlp_stack,
)

_SCORE_DECIMALS = 6


@dataclass(frozen=True)
class RawScoreSample:
    sample_id: str
    language: str
    text: str


@dataclass(frozen=True)
class RawScoreHit:
    sample_id: str
    language: str
    entity: str
    start: int
    end: int
    score: float
    recognizer_name: str
    text: str


@dataclass(frozen=True)
class RawScoreSnapshot:
    nlp_engine_name: str
    models: tuple[tuple[str, str], ...]
    package_pins: tuple[tuple[str, str], ...]
    hits: tuple[RawScoreHit, ...]


@dataclass(frozen=True)
class RawScoreDelta:
    sample_id: str
    language: str
    entity: str
    start: int
    end: int
    recognizer_name: str
    reference_score: float | None
    actual_score: float | None


# Context-bearing lines exercise LemmaContextAwareEnhancer; bare lines capture
# the unboosted pattern score.
FROZEN_RAW_SCORE_SAMPLES: tuple[RawScoreSample, ...] = (
    RawScoreSample(
        "iban_context_en",
        "en",
        "Please send the international bank account IBAN FR49 3000 1000 6400 0000 1245 618 today.",
    ),
    RawScoreSample(
        "iban_bare_en",
        "en",
        "FR49 3000 1000 6400 0000 1245 618",
    ),
    RawScoreSample(
        "nhs_context_en",
        "en",
        "The national health service nhs number is 100 000 0001.",
    ),
    RawScoreSample(
        "nhs_bare_en",
        "en",
        "100 000 0001",
    ),
    RawScoreSample(
        "bank_context_en",
        "en",
        "Wire the bank routing account 100000175 via aba.",
    ),
    RawScoreSample(
        "itin_context_en",
        "en",
        "Taxpayer itin identification 900501000 on file.",
    ),
    RawScoreSample(
        "credit_card_context_en",
        "en",
        "Please charge my credit card 4100 0000 0013 7894.",
    ),
    RawScoreSample(
        "credit_card_bare_en",
        "en",
        "4100 0000 0013 7894",
    ),
    RawScoreSample(
        "us_passport_context_en",
        "en",
        "Passport travel document C12345678.",
    ),
    RawScoreSample(
        "ner_bait_en",
        "en",
        "Alice Johnson works at Microsoft in Seattle with the United Nations.",
    ),
    RawScoreSample(
        "iban_context_fr",
        "fr",
        "Virement iban banque compte FR14 3000 1000 6400 0000 1234 511 merci.",
    ),
    RawScoreSample(
        "credit_card_context_fr",
        "fr",
        "Payer par carte crédit bancaire 4100 0000 0000 0001.",
    ),
    RawScoreSample(
        "nir_context_fr",
        "fr",
        "Numéro de sécurité sociale nir 1 85 01 75 116 001 92.",
    ),
    RawScoreSample(
        "fr_passport_context_fr",
        "fr",
        "Passeport français document voyage 10AB10000.",
    ),
    RawScoreSample(
        "fr_id_card_context_fr",
        "fr",
        "Carte nationale d'identité 120000000000.",
    ),
    RawScoreSample(
        "ner_bait_fr",
        "fr",
        "Marie Dupont travaille à Paris pour l'Organisation mondiale de la santé.",
    ),
)


def _quantize_score(score: float) -> float:
    return round(float(score), _SCORE_DECIMALS)


def _hit_key(hit: RawScoreHit) -> tuple[str, str, str, int, int, str]:
    return (hit.sample_id, hit.language, hit.entity, hit.start, hit.end, hit.recognizer_name)


def _entities_for_language(registry: Any, language: str) -> list[str]:
    entities: set[str] = set()
    for recognizer in registry.recognizers:
        if getattr(recognizer, "supported_language", None) != language:
            continue
        entities.update(str(entity) for entity in recognizer.supported_entities)
    return sorted(entities)


def _recognizers_for_language(registry: Any, language: str) -> list[Any]:
    recognizers = [
        recognizer
        for recognizer in registry.recognizers
        if getattr(recognizer, "supported_language", None) == language
    ]
    return sorted(recognizers, key=lambda item: str(getattr(item, "name", "")))


def _attach_recognizer_name(results: Sequence[RecognizerResult], recognizer: Any) -> None:
    name = str(getattr(recognizer, "name", "unknown"))
    for result in results:
        metadata = dict(result.recognition_metadata or {})
        metadata.setdefault("recognizer_name", name)
        result.recognition_metadata = metadata


def _collect_raw_results(
    *,
    analyzer: AnalyzerEngine,
    registry: Any,
    sample: RawScoreSample,
) -> list[RecognizerResult]:
    """Per-recognizer scores after context enhancement, before Presidio dedup.

    ``AnalyzerEngine.analyze`` collapses overlapping spans via a set-ordered
    recognizer list, which is not stable across runs. Lemma equivalence needs
    every recognizer's raw score.
    """
    entities = _entities_for_language(registry, sample.language)
    recognizers = _recognizers_for_language(registry, sample.language)
    if not entities or not recognizers:
        return []
    nlp_artifacts = analyzer.nlp_engine.process_text(sample.text, sample.language)
    raw_results: list[RecognizerResult] = []
    for recognizer in recognizers:
        current = recognizer.analyze(
            text=sample.text,
            entities=entities,
            nlp_artifacts=nlp_artifacts,
        )
        if not current:
            continue
        _attach_recognizer_name(current, recognizer)
        raw_results.extend(current)
    return analyzer._enhance_using_context(
        sample.text,
        raw_results,
        nlp_artifacts,
        recognizers,
        None,
    )


def capture_raw_score_snapshot(
    samples: Sequence[RawScoreSample] = FROZEN_RAW_SCORE_SAMPLES,
) -> RawScoreSnapshot:
    resolved_nlp = get_shield_nlp_configuration()
    nlp_engine, registry = create_shield_nlp_stack()
    analyzer = AnalyzerEngine(
        nlp_engine=nlp_engine,
        supported_languages=ENTITY_VALID_LANGUAGES,
        registry=registry,
    )
    hits: list[RawScoreHit] = []
    for sample in samples:
        for result in _collect_raw_results(analyzer=analyzer, registry=registry, sample=sample):
            start = int(result.start)
            end = int(result.end)
            metadata = result.recognition_metadata or {}
            hits.append(
                RawScoreHit(
                    sample_id=sample.sample_id,
                    language=sample.language,
                    entity=str(result.entity_type),
                    start=start,
                    end=end,
                    score=_quantize_score(float(result.score or 0.0)),
                    recognizer_name=str(metadata.get("recognizer_name") or "unknown"),
                    text=sample.text[start:end],
                )
            )
    models = tuple(
        (str(entry["lang_code"]), str(entry["model_name"]))
        for entry in resolved_nlp["models"]
    )
    pins = tuple(sorted(engine_model_pins().items()))
    ordered = tuple(sorted(hits, key=_hit_key))
    return RawScoreSnapshot(
        nlp_engine_name=str(resolved_nlp["nlp_engine_name"]),
        models=models,
        package_pins=pins,
        hits=ordered,
    )


def snapshot_has_spacy_recognizer(snapshot: RawScoreSnapshot) -> bool:
    return any(hit.recognizer_name == SPACY_NLP_RECOGNIZER_NAME for hit in snapshot.hits)


def diff_raw_score_snapshots(
    reference: RawScoreSnapshot,
    actual: RawScoreSnapshot,
) -> list[RawScoreDelta]:
    reference_by_key = {_hit_key(hit): hit for hit in reference.hits}
    actual_by_key = {_hit_key(hit): hit for hit in actual.hits}
    deltas: list[RawScoreDelta] = []
    for key in sorted(set(reference_by_key) | set(actual_by_key)):
        left = reference_by_key.get(key)
        right = actual_by_key.get(key)
        left_score = None if left is None else left.score
        right_score = None if right is None else right.score
        if left_score == right_score:
            continue
        sample_id, language, entity, start, end, recognizer_name = key
        deltas.append(
            RawScoreDelta(
                sample_id=sample_id,
                language=language,
                entity=entity,
                start=start,
                end=end,
                recognizer_name=recognizer_name,
                reference_score=left_score,
                actual_score=right_score,
            )
        )
    return deltas


def snapshot_to_payload(snapshot: RawScoreSnapshot) -> dict[str, Any]:
    return {
        "nlp_engine_name": snapshot.nlp_engine_name,
        "models": [{"lang_code": lang, "model_name": name} for lang, name in snapshot.models],
        "package_pins": dict(snapshot.package_pins),
        "hits": [asdict(hit) for hit in snapshot.hits],
    }


def snapshot_from_payload(payload: Mapping[str, Any]) -> RawScoreSnapshot:
    models = tuple(
        (str(entry["lang_code"]), str(entry["model_name"]))
        for entry in payload["models"]
    )
    pins_raw = payload["package_pins"]
    if not isinstance(pins_raw, Mapping):
        raise ValueError("package_pins must be a mapping")
    hits = tuple(
        RawScoreHit(
            sample_id=str(hit["sample_id"]),
            language=str(hit["language"]),
            entity=str(hit["entity"]),
            start=int(hit["start"]),
            end=int(hit["end"]),
            score=_quantize_score(float(hit["score"])),
            recognizer_name=str(hit["recognizer_name"]),
            text=str(hit["text"]),
        )
        for hit in payload["hits"]
    )
    return RawScoreSnapshot(
        nlp_engine_name=str(payload["nlp_engine_name"]),
        models=models,
        package_pins=tuple(sorted((str(key), str(value)) for key, value in pins_raw.items())),
        hits=hits,
    )


def write_raw_score_snapshot(path: Path, snapshot: RawScoreSnapshot) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(snapshot_to_payload(snapshot), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def load_raw_score_snapshot(path: Path) -> RawScoreSnapshot:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping):
        raise ValueError(f"raw score snapshot must be an object: {path}")
    return snapshot_from_payload(payload)
