"""Declarative TaskSpec for mandatory promoted artifacts."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel

from core.config.types import DocumentType, PolicyEnforcement, TaskName


@dataclass(frozen=True)
class TaskSpec[T: BaseModel]:
    """Per-task contract for a mandatory promoted artifact.

    Domain modules supply models + gate functions. Resolve / promote write paths
    are generated from this spec - no per-task path façades.
    """

    name: TaskName | str
    model: type[T]
    packaged_seed_path: Path
    promoted_env: str
    document_type: DocumentType | None = None
    policy_enforcement: frozenset[PolicyEnforcement] = field(default_factory=frozenset)

    @property
    def key(self) -> str:
        return self.name.value if isinstance(self.name, TaskName) else str(self.name)
