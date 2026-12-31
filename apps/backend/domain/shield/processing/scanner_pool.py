"""Scanner pool for lazy loading and caching scanner dependencies"""

from collections import OrderedDict
from logging import Logger
from threading import Lock

from core.logger import get_logger
from domain.shield.scanners import EntityScanner, RegexScanner, SubstringScanner
from domain.shield.scanners.entity import EntityLanguage, EntityScannerConfig, EntityScannerResources
from domain.shield.scanners.regex import RegexScannerConfig
from domain.shield.scanners.span_detector import SpanDetector
from domain.shield.scanners.substring import SubstringScannerConfig

type EntityScannerCacheKey = tuple[
    str,
    str,
    tuple[str, ...],
    tuple[tuple[str, float], ...],
]


class ScannerPool:
    """
    Singleton scanner pool for lazy loading and caching scanner dependencies.

    EntityScannerResources holds the shared NLP stack (spaCy tokenizer/lemmatizer
    plus Presidio analyzer). Contextual span detection is a remote
    ``SpanDetector`` injected at the composition root.
    Scanner configs (entities, language, threshold, etc.) can be updated on-the-fly.
    """

    _instance: "ScannerPool | None" = None
    _span_detector: SpanDetector | None
    _entity_resources: EntityScannerResources | None
    _entity_scanner_cache: "OrderedDict[EntityScannerCacheKey, EntityScanner]"
    _substring_scanner_cache: "OrderedDict[tuple[str, ...], SubstringScanner]"
    _regex_scanner_cache: "OrderedDict[tuple[str, ...], RegexScanner]"
    _logger: Logger
    _entity_resources_lock: Lock
    _max_entity_scanner_cache: int = 32
    _max_substring_scanner_cache: int = 64
    _max_regex_scanner_cache: int = 64

    def __new__(cls) -> "ScannerPool":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._span_detector = None
            cls._instance._entity_resources = None
            cls._instance._entity_scanner_cache = OrderedDict()
            cls._instance._substring_scanner_cache = OrderedDict()
            cls._instance._regex_scanner_cache = OrderedDict()
            cls._instance._logger = get_logger("shield.scanner_pool")
            cls._instance._entity_resources_lock = Lock()
            cls._instance._logger.info(
                (
                    "scanner_pool.initialized: entity_cache_limit=%s "
                    "substring_cache_limit=%s regex_cache_limit=%s"
                ),
                cls._max_entity_scanner_cache,
                cls._max_substring_scanner_cache,
                cls._max_regex_scanner_cache,
            )
        return cls._instance

    def get_entity_scanner(
        self,
        entities: list[str],
        language: str,
        *,
        entity_thresholds: dict[str, float] | None = None,
        source_type: str = "prompt",
    ) -> EntityScanner:
        """
        Get EntityScanner with updated configuration.

        Shared NLP resources (tokenizer/lemmatizer + analyzer) load once on
        first call. Subsequent calls reuse the scanner with updated config.

        Args:
            entities: List of entity types to detect
            language: Language code (e.g., 'en', 'fr') or 'auto'
            entity_thresholds: Per-scan cutoff overrides (eval candidates / tests)
            source_type: Input source category (prompt, image_ocr, pdf_page, ...)

        Returns:
            EntityScanner with updated configuration
        """
        entity_thresholds = entity_thresholds or {}
        config = EntityScannerConfig(
            entities=entities,
            language=EntityLanguage(str(language)),
            entity_thresholds=entity_thresholds,
            source_type=source_type,
        )

        cache_key = (
            str(language),
            str(source_type),
            tuple(sorted(entities)),
            tuple(sorted(entity_thresholds.items())),
        )
        cached = self._entity_scanner_cache.get(cache_key)
        if cached:
            self._entity_scanner_cache.move_to_end(cache_key)
            return cached

        resources = self._get_entity_resources()
        scanner = EntityScanner(config, resources=resources)
        self._entity_scanner_cache[cache_key] = scanner
        if len(self._entity_scanner_cache) > self._max_entity_scanner_cache:
            self._entity_scanner_cache.popitem(last=False)
        return scanner

    def get_substring_scanner(self, banned_words: list[str]) -> SubstringScanner:
        """
        Get SubstringScanner with updated configuration.

        Scanner instances are cached by normalized config.

        Args:
            banned_words: List of banned substrings

        Returns:
            SubstringScanner with updated configuration
        """
        normalized_words = tuple(sorted(set(banned_words)))
        cached = self._substring_scanner_cache.get(normalized_words)
        if cached:
            self._substring_scanner_cache.move_to_end(normalized_words)
            return cached

        self._logger.debug(
            "scanner_pool.scanner_created: kind=substring banned_words=%s",
            len(normalized_words),
        )
        scanner = SubstringScanner(SubstringScannerConfig(banned_words=list(normalized_words)))
        self._substring_scanner_cache[normalized_words] = scanner
        if len(self._substring_scanner_cache) > self._max_substring_scanner_cache:
            self._substring_scanner_cache.popitem(last=False)
        return scanner

    def get_regex_scanner(self, patterns: list[str]) -> RegexScanner:
        """
        Get RegexScanner with updated configuration.

        Scanner instances are cached by normalized config.

        Args:
            patterns: List of regex patterns

        Returns:
            RegexScanner with updated configuration
        """
        normalized_patterns = tuple(sorted(set(patterns)))
        cached = self._regex_scanner_cache.get(normalized_patterns)
        if cached:
            self._regex_scanner_cache.move_to_end(normalized_patterns)
            return cached

        self._logger.debug(
            "scanner_pool.scanner_created: kind=regex patterns=%s",
            len(normalized_patterns),
        )
        scanner = RegexScanner(RegexScannerConfig(patterns=list(normalized_patterns)))
        self._regex_scanner_cache[normalized_patterns] = scanner
        if len(self._regex_scanner_cache) > self._max_regex_scanner_cache:
            self._regex_scanner_cache.popitem(last=False)
        return scanner

    def clear_cache(self) -> None:
        """Clear all cached scanners (useful for testing or memory management)"""
        self._logger.info(
            (
                "scanner_pool.cache_cleared: entity_scanners=%s "
                "substring_scanners=%s regex_scanners=%s"
            ),
            len(self._entity_scanner_cache),
            len(self._substring_scanner_cache),
            len(self._regex_scanner_cache),
        )
        self._entity_resources = None
        self._entity_scanner_cache.clear()
        self._substring_scanner_cache.clear()
        self._regex_scanner_cache.clear()

    def configure_detector(self, detector: SpanDetector) -> None:
        """Inject the contextual span detector. Rebuilds entity resources if it changes."""
        previous = self._span_detector
        if previous is detector:
            return
        self._span_detector = detector
        self._entity_resources = None
        self._entity_scanner_cache.clear()
        if previous is not None:
            previous.close()

    def close_detector(self) -> None:
        """Teardown counterpart to :meth:`configure_detector`."""
        detector = self._span_detector
        self._span_detector = None
        self._entity_resources = None
        self._entity_scanner_cache.clear()
        if detector is not None:
            detector.close()

    def warmup(self) -> None:
        """Preload entity-scanner resources to avoid first-request cold starts."""
        _ = self._get_entity_resources()

    def _require_detector(self) -> SpanDetector:
        if self._span_detector is None:
            raise RuntimeError("SpanDetector is not configured")
        return self._span_detector

    def _get_entity_resources(self) -> EntityScannerResources:
        if self._entity_resources is None:
            with self._entity_resources_lock:
                if self._entity_resources is None:
                    self._logger.info(
                        "scanner_pool.entity_resources_created: component=entity_scanner_resources"
                    )
                    self._entity_resources = EntityScannerResources(self._require_detector())
        return self._entity_resources


def get_scanner_pool() -> ScannerPool:
    """Get the singleton ScannerPool instance"""
    return ScannerPool()
