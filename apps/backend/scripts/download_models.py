"""Provision NLTK, spaCy, calibration seed, and (optionally) ONNX Privacy Filter weights."""

from __future__ import annotations

import importlib
import os
import subprocess
import sys

import nltk
import spacy

from core.config.registry import shield_calibration_spec
from core.config.runtime import get_task_runtime
from domain.shield.core.model_bootstrap import ensure_pip_available

NLTK_RESOURCES = ("punkt", "punkt_tab")
SPACY_MODELS = ("en_core_web_sm", "fr_core_news_sm")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _ensure_nltk() -> None:
    nltk_data = os.environ.get("NLTK_DATA", "/usr/local/nltk_data")
    os.makedirs(nltk_data, exist_ok=True)
    if nltk_data not in nltk.data.path:
        nltk.data.path.append(nltk_data)

    for resource in NLTK_RESOURCES:
        try:
            nltk.data.find(f"tokenizers/{resource}")
            print(f"NLTK resource {resource} ready.")
        except LookupError:
            print(f"Downloading NLTK resource: {resource}...")
            nltk.download(resource, download_dir=nltk_data)


def _ensure_spacy(force_refresh: bool) -> None:
    spacy_model_dir = os.environ.get("SPACY_MODEL_DIR", "/data/models/spacy")
    os.makedirs(spacy_model_dir, exist_ok=True)
    if spacy_model_dir not in sys.path:
        sys.path.insert(0, spacy_model_dir)
    ensure_pip_available()

    for model in SPACY_MODELS:
        if spacy.util.is_package(model) and not force_refresh:
            print(f"spaCy model {model} ready.")
            continue
        print(f"Installing spaCy model: {model} into {spacy_model_dir}...")
        env = os.environ.copy()
        env["PIP_TARGET"] = spacy_model_dir
        env.setdefault("PIP_NO_DEPS", "1")
        env.setdefault("PIP_DISABLE_PIP_VERSION_CHECK", "1")
        subprocess.run([sys.executable, "-m", "spacy", "download", model], check=True, env=env)
        importlib.invalidate_caches()


def _ensure_onnx_if_enabled() -> None:
    if not _env_bool("ENABLE_ONNX", False):
        print("ENABLE_ONNX is false; skipping ONNX Privacy Filter model download.")
        return

    from domain.shield.engines.privacy_filter.snapshot import download_privacy_filter_snapshot

    force_refresh = _env_bool("ONNX_FORCE_REFRESH", False)
    path = download_privacy_filter_snapshot(force_refresh=force_refresh)
    print(f"ONNX Privacy Filter snapshot ready at {path}")


def main() -> None:
    force_refresh = _env_bool("SHIELD_MODEL_FORCE_REFRESH", False)
    _ensure_nltk()
    _ensure_spacy(force_refresh=force_refresh)
    path = get_task_runtime(shield_calibration_spec()).ensure_seeded()
    print(f"Shield calibration seed ready at {path}")
    _ensure_onnx_if_enabled()


if __name__ == "__main__":
    main()
