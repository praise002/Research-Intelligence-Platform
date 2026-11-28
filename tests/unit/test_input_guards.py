import pytest

from src.agent.input_guards import redact_pii


@pytest.mark.parametrize(
    "text",
    [
        "Launched 2026-06-19.",
        "Plans changed 2024 - 2026.",
        "Volume of 10 000 000 NGN.",
        "Fee fell from 1 500 to 1 000.",
        "Version 3.14.159 shipped.",
        "Revenue: 250000000 in 2025.",
    ],
)
def test_redact_pii_keeps_business_figures(text: str):
    assert redact_pii(text) == text


@pytest.mark.parametrize(
    "number",
    [
        "+234 801 234 5678",
        "+14155552671",
        "(415) 555-2671",
        "415-555-2671",
        "0801 234 5678",
        "08012345678",
        "020 7946 0958",
    ],
)
def test_redact_pii_removes_phone_numbers(number: str):
    assert redact_pii(f"Call {number} today") == "Call [PHONE REDACTED] today"


def test_redact_pii_removes_email():
    assert redact_pii("mail ada@example.com") == "mail [EMAIL REDACTED]"
