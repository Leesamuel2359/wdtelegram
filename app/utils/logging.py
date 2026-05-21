from __future__ import annotations

import logging
import re

try:
    import structlog
except ImportError:  # pragma: no cover - dependency is listed; fallback keeps local tooling usable.
    structlog = None


class _SecretRedactionFilter(logging.Filter):
    _telegram_token_pattern = re.compile(r"/bot[^/\s\"]+")

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = self._telegram_token_pattern.sub("/bot<redacted>", message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    redaction_filter = _SecretRedactionFilter()
    logging.getLogger().addFilter(redaction_filter)
    for noisy_logger in ("httpx", "httpcore", "telegram"):
        logger = logging.getLogger(noisy_logger)
        logger.setLevel(logging.WARNING)
        logger.addFilter(redaction_filter)
    if structlog:
        structlog.configure(
            processors=[
                structlog.contextvars.merge_contextvars,
                structlog.processors.TimeStamper(fmt="iso"),
                structlog.processors.add_log_level,
                structlog.processors.StackInfoRenderer(),
                structlog.processors.format_exc_info,
                structlog.processors.JSONRenderer(),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(getattr(logging, level.upper(), logging.INFO)),
            logger_factory=structlog.stdlib.LoggerFactory(),
            cache_logger_on_first_use=True,
        )
