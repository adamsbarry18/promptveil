from pydantic import Field

from core.logger import get_logger
from domain.shield.scanners.base import BaseScanner, BaseScannerConfig, ScanDetection, ScanResult


class SubstringScannerConfig(BaseScannerConfig):
    """Configuration for the substring scanner"""

    banned_words: list[str] = Field(default_factory=list)


class SubstringScanner(BaseScanner[SubstringScannerConfig]):
    def __init__(self, config: SubstringScannerConfig):
        super().__init__(config)
        self._logger = get_logger("shield.substring")

    @classmethod
    def default_config(cls) -> SubstringScannerConfig:
        return SubstringScannerConfig()

    def scan(self, prompt: str) -> ScanResult:
        scan_detections = []
        risk_score = 0.0
        prompt_lower = prompt.lower()

        for raw_word in self.get_config().banned_words:
            word = str(raw_word or "").strip()
            if not word:
                continue

            normalized_word = word.lower()
            start = 0
            while True:
                # Find the next occurrence of the word (case-insensitive)
                index = prompt_lower.find(normalized_word, start)
                if index == -1:
                    break

                detection = ScanDetection(
                    start=index,
                    end=index + len(word),
                    entity="BANNED_WORD",
                    score=1.0,  # Full confidence for exact matches
                    explanation=f"Found banned word: {word}",
                    metadata={"banned_word": word, "text": prompt[index : index + len(word)]},
                )
                scan_detections.append(detection)
                risk_score = max(risk_score, 1.0)

                start = index + 1

        is_valid = len(scan_detections) == 0

        return ScanResult(
            scan_detections=scan_detections,
            is_valid=is_valid,
            risk_score=risk_score,
        )

    def anonymize(self, prompt: str, scan_detections: list[ScanDetection]) -> str:
        return super().anonymize(prompt, scan_detections)
