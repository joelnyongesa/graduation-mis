import json
import logging
import sys

from apps.core.json_logging import JsonFormatter


def _record(msg="household %s processed", args=("KEN-2026-000123",), exc_info=None):
    return logging.LogRecord("apps.test", logging.INFO, __file__, 1, msg, args, exc_info)


def test_formats_record_as_single_line_json():
    line = JsonFormatter().format(_record())

    assert "\n" not in line
    data = json.loads(line)
    assert data["severity"] == "INFO"
    assert data["logger"] == "apps.test"
    assert data["message"] == "household KEN-2026-000123 processed"
    assert data["timestamp"].endswith("+00:00")


def test_includes_exception_traceback():
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        record = _record(msg="failed", args=(), exc_info=sys.exc_info())

    data = json.loads(JsonFormatter().format(record))

    assert "RuntimeError: boom" in data["exception"]
