import logging

import pytest
from django.conf import settings

from apps.core.logging_filters import REDACTED, PiiRedactingFilter, redact_text


def _filtered(msg, args=(), **extra):
    record = logging.LogRecord("apps.test", logging.INFO, __file__, 1, msg, args, None)
    for key, value in extra.items():
        setattr(record, key, value)
    assert PiiRedactingFilter().filter(record) is True
    return record


def test_redacts_pii_keys_in_a_dict_argument():
    record = _filtered("saved %s", ({"first_name": "Amina", "code": "KEN-2026-000001"},))

    message = record.getMessage()
    assert "Amina" not in message
    assert "KEN-2026-000001" in message
    assert REDACTED in message


def test_redacts_pii_keys_in_a_mapping_argument():
    # A single dict argument becomes record.args itself, for %(name)s formatting.
    args = ({"phone_number": "0712345678", "code": "KEN-2026-000001"},)
    record = _filtered("phone %(phone_number)s for %(code)s", args)

    assert record.getMessage() == f"phone {REDACTED} for KEN-2026-000001"


def test_redacts_nested_dicts_and_lists():
    record = _filtered("rows %s", ([{"payload": {"national_id": "12345678"}}],))

    assert "12345678" not in record.getMessage()


def test_redacts_extra_attributes():
    record = _filtered("enrolled", national_id="12345678", code="KEN-2026-000001")

    assert record.national_id == REDACTED
    assert record.code == "KEN-2026-000001"


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("first_name=Amina saved", "Amina"),
        ("phone_number: 0712345678", "0712345678"),
        ('{"national_id": "12345678", "x": 1}', "12345678"),
        ("{'last_name': 'Otieno Wanjiru'}", "Otieno Wanjiru"),
        ("notes='met at the market'", "met at the market"),
        ("email=user@example.org,", "user@example.org"),
    ],
)
def test_redacts_key_value_text(text, secret):
    redacted = redact_text(text)

    assert secret not in redacted
    assert REDACTED in redacted


def test_redacts_key_value_text_built_from_args():
    record = _filtered("first_name=%s code=%s", ("Amina", "KEN-2026-000001"))

    assert record.getMessage() == f"first_name={REDACTED} code=KEN-2026-000001"


def test_leaves_messages_without_pii_unchanged():
    record = _filtered("household %s processed", ("KEN-2026-000123",))

    assert record.getMessage() == "household KEN-2026-000123 processed"


def test_does_not_match_keys_inside_longer_words():
    assert redact_text("unique_email_count=3") == "unique_email_count=3"


def test_keeps_a_record_whose_arguments_do_not_fit_the_format():
    record = _filtered("two %s %s", ("only-one",))

    assert record.msg == "two %s %s"


def test_filter_is_attached_to_the_console_handler():
    handler = settings.LOGGING["handlers"]["console"]

    assert "pii" in handler["filters"]
    assert (
        settings.LOGGING["filters"]["pii"]["()"] == "apps.core.logging_filters.PiiRedactingFilter"
    )


def test_configured_logging_redacts_what_reaches_the_output():
    console = next(
        handler
        for handler in logging.getLogger().handlers
        if any(isinstance(f, PiiRedactingFilter) for f in handler.filters)
    )
    record = logging.LogRecord(
        "apps.test", logging.INFO, __file__, 1, "phone_number=%s", ("0712",), None
    )

    console.filter(record)

    assert "0712" not in record.getMessage()
