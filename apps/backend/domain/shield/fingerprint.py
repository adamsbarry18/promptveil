"""Shield-specific content fingerprints for ZenML cache keys.

Generic path hashing lives in ``toolkit.ml.fingerprint``. This module keeps
engine/package and policy digests that are shield-domain only.
"""

from __future__ import annotations

import hashlib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from pathlib import Path
from collections.abc import Iterable
import hashlib


def _iter_files(path: Path) -> Iterable[Path]:
    if path.is_dir():
        yield from (candidate for candidate in sorted(path.rglob("*")) if candidate.is_file())
    elif path.is_file():
        yield path


def fingerprint_paths(paths: Iterable[str | Path]) -> str:
    """Return a stable SHA-256 content digest for files/directories."""
    digest = hashlib.sha256()
    for raw in paths:
        path = Path(raw)
        digest.update(f"path:{raw}".encode())
        matched = False
        for file_path in _iter_files(path):
            matched = True
            stat = file_path.stat()
            digest.update(f"file:{file_path}:{stat.st_size}".encode())
            with file_path.open("rb") as handle:
                while chunk := handle.read(1024 * 1024):
                    digest.update(chunk)
        if not matched:
            digest.update(b"missing")
    return digest.hexdigest()

_SCANNERS_DIR = Path(__file__).parent / "scanners"
_TUNING_DIR = Path(__file__).parent / "tuning"
_POLICY_SCHEMAS = Path(__file__).parent / "policy" / "schemas.py"

# Packages whose weights/behaviour drive corpus scores. Their versions are folded
# into the engine fingerprint so an upgrade invalidates cached scan results.
_ENGINE_PACKAGES = ("presidio-analyzer", "spacy")


def engine_model_pins() -> dict[str, str]:
    """Installed engine package versions.

    Missing local packages are omitted (not pinned as ``<absent>``) so the
    artifact only records packages that actually influenced the fit
    environment.
    """
    pins: dict[str, str] = {}
    for package in _ENGINE_PACKAGES:
        try:
            pins[package] = version(package)
        except PackageNotFoundError:
            continue
    return pins


def _package_versions() -> str:
    parts: list[str] = []
    for package in _ENGINE_PACKAGES:
        try:
            parts.append(f"{package}=={version(package)}")
        except PackageNotFoundError:
            parts.append(f"{package}==<absent>")
    return ";".join(parts)


def scanner_config_fingerprint() -> str:
    """Digest of scanner YAML config plus local scanning engine identity.

    Covers ``domain/shield/scanners/*.yml`` and installed Presidio/spaCy
    versions. Remote Privacy Filter identity is logged at detector startup,
    not folded into this digest.
    """
    digest = hashlib.sha256()
    digest.update(fingerprint_paths([_SCANNERS_DIR]).encode())
    digest.update(_package_versions().encode())
    return digest.hexdigest()


def threshold_selection_fingerprint() -> str:
    """Digest of threshold optimization code that affects candidate selection."""
    return fingerprint_paths(
        [
            _TUNING_DIR / "selection.py",
            _TUNING_DIR / "strategies.py",
            _TUNING_DIR / "promotion.py",
            _TUNING_DIR / "types.py",
            _TUNING_DIR / "fit_select.py",
            _TUNING_DIR / "train_case_eval.py",
        ]
    )


def shield_policy_fingerprint() -> str:
    """Digest of offline policy YAML + schema (fit/select cache key)."""
    from domain.shield.policy.load import SHIELD_POLICY_PATH

    return fingerprint_paths([SHIELD_POLICY_PATH, _POLICY_SCHEMAS])
