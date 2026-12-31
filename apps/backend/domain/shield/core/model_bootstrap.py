from __future__ import annotations

import importlib.util
import os
import sys
from collections.abc import Mapping
from pathlib import Path

import spacy


def _ensure_spacy_model_dir_on_path() -> None:
    """Expose volume-backed spaCy installs (``SPACY_MODEL_DIR``) to package lookup."""
    spacy_model_dir = os.environ.get("SPACY_MODEL_DIR", "").strip()
    if not spacy_model_dir:
        return
    model_path = Path(spacy_model_dir)
    if not model_path.is_dir():
        return
    resolved = str(model_path.resolve())
    if resolved not in sys.path:
        sys.path.insert(0, resolved)


def _spacy_model_names(nlp_configuration: Mapping[str, object]) -> list[str]:
    models = nlp_configuration.get("models")
    if not isinstance(models, list):
        return []

    names: list[str] = []
    for raw_model in models:
        if not isinstance(raw_model, dict):
            continue
        model_name = str(raw_model.get("model_name", "")).strip()
        if model_name:
            names.append(model_name)
    return names


def spacy_models_missing(nlp_configuration: Mapping[str, object]) -> list[str]:
    _ensure_spacy_model_dir_on_path()
    return [
        model_name
        for model_name in _spacy_model_names(nlp_configuration)
        if not (spacy.util.is_package(model_name) or Path(model_name).exists())
    ]


def ensure_pip_available() -> None:
    """Ensure ``pip`` is importable (needed by ``spacy download`` / Presidio).

    uv-managed virtualenvs often omit pip. Prefer provisioning models with
    ``scripts/download_models.py`` rather than relying on this at scan time.
    """
    if importlib.util.find_spec("pip") is not None:
        return

    import ensurepip
    import subprocess

    try:
        ensurepip.bootstrap(upgrade=True)
    except (subprocess.CalledProcessError, OSError) as exc:
        raise RuntimeError(
            "pip is not available in this environment and ensurepip bootstrap failed "
            "(common with uv-managed virtualenvs). Install pip into the project env "
            "(`uv pip install pip`) or provision shield models with "
            "`uv run python scripts/download_models.py`."
        ) from exc
