import abc

from pydantic import BaseModel

from core.json_types import JsonObject


class ScanDetection(BaseModel):
    """
    Represents a detection that was made by the scanner.
    """

    start: int
    end: int
    entity: str
    score: float
    explanation: str | None = None
    metadata: JsonObject | None = None


class ScanResult(BaseModel):
    """
    Represents the result of scanning a prompt.

    Attributes:
        is_valid (bool): A flag indicating whether the prompt is valid or not.
        risk_score (float): Risk score where 0 means no risk and 1 means high risk.
    """

    scan_detections: list[ScanDetection]
    is_valid: bool
    risk_score: float
    diagnostics: JsonObject | None = None


class BaseScannerConfig(BaseModel):
    """Configuration for a scanner"""

    pass


class BaseScanner[T: BaseScannerConfig]:
    def __init__(self, config: T | None = None):
        self._config = config or self.default_config()

    @classmethod
    @abc.abstractmethod
    def default_config(cls) -> T:
        pass

    @abc.abstractmethod
    def scan(self, prompt: str) -> ScanResult:
        pass

    def anonymize(self, prompt: str, scan_detections: list[ScanDetection]) -> str:
        """Compatibility wrapper around the shared shield anonymizer."""
        from domain.shield.processing.anonymizers import default_anonymizer

        return default_anonymizer.anonymize(prompt, scan_detections)

    def get_config(self) -> T:
        return self._config

    def set_config(self, config: T) -> None:
        self._config = config
