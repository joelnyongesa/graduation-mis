"""JSON log formatter for production (one JSON object per line on stdout).

Uses only the standard library. Fields follow names that Google Cloud Logging
recognises (`severity`, `message`). Personal data is redacted before formatting by
`apps.core.logging_filters.PiiRedactingFilter` on the handler (SPEC.md §8.3).
"""

import json
import logging
from datetime import UTC, datetime


class JsonFormatter(logging.Formatter):
    """Format a log record as a single-line JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)
