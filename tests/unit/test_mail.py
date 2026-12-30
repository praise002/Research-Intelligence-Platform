"""Account emails stay best effort: a provider failure is only logged."""

from unittest.mock import patch

from fastapi_mail import FastMail

from src import mail


async def test_deliver_account_email_failure_is_not_raised(monkeypatch):
    async def refuse(*_args, **_kwargs):
        raise ConnectionError("550 ada@example.com: mailbox unavailable")

    monkeypatch.setattr(FastMail, "send_message", refuse)

    with patch.object(mail, "log") as log:
        await mail._deliver("Subject", "ada@example.com", "<p>Hi</p>")

    assert "ada@example.com" not in str(log.mock_calls)
    assert log.error.call_args.kwargs["error"] == "ConnectionError"
