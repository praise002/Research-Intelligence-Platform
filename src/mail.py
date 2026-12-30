"""
Transactional email, sent over SMTP.

Account emails are best effort: a template, configuration or provider failure is
logged and never fails the request that triggered it. Report and alert emails
raise ServiceError instead, so their delivery can be tried again.
"""

import uuid
from datetime import date

import jinja2

# import resend
from fastapi import BackgroundTasks
from fastapi_mail import FastMail, MessageSchema, MessageType
from markdown_it import MarkdownIt
from mjml import mjml2html

from src.auth.config import TEMPLATE_DIR, conf
from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import ServiceError
from src.utils.text import remove_control_characters

log = get_logger(__name__)

templates_env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(TEMPLATE_DIR), autoescape=True
)

# resend.api_key = settings.RESEND_API_KEY

EMAIL_TEMPLATES = {
    "welcome": ("welcome_message.mjml", "Account Verified"),
    "verify_email": ("code.mjml", "Verify your email"),
    "password_reset": ("code.mjml", "Reset your password"),
    "test": ("test_email.mjml", "Test Email"),
}

# A report quotes pages we fetched. Raw HTML is escaped, unsafe link schemes are
# left as text, and images are off so no remote address is loaded on opening.
report_markdown = (
    MarkdownIt("commonmark", {"html": False}).enable("table").disable("image")
)


def render_mjml_template(template_name: str, context: dict) -> str:
    """Render the template with Jinja, then compile the MJML to HTML."""
    mjml_content = templates_env.get_template(template_name).render(**context)
    return mjml2html(mjml_content)


async def _send(
    subject: str, email_to: str, html: str, idempotency_key: str | None = None
) -> None:
    """Hand one email to the SMTP server. Whatever it raises reaches the caller."""
    # Resend is switched off until there is a verified sending domain. With it,
    # production sent through Resend, which sends a repeated key only once:
    #
    # if settings.ENVIRONMENT == "production":
    #     await asyncio.to_thread(
    #         resend.Emails.send,
    #         {
    #             "from": settings.RESEND_FROM_EMAIL,
    #             "to": email_to,
    #             "subject": subject,
    #             "html": html,
    #         },
    #         {"idempotency_key": idempotency_key} if idempotency_key else None,
    #     )
    #     return
    message = MessageSchema(
        subject=subject,
        recipients=[email_to],  # type: ignore
        body=html,
        subtype=MessageType.html,
    )
    await FastMail(conf).send_message(message)


async def _deliver(subject: str, email_to: str, html: str) -> None:
    try:
        await _send(subject, email_to, html)
    except Exception as exc:  # any provider failure; the request already succeeded
        # Only the kind of error: its text can hold the recipient's address.
        log.error("email.delivery_failed", subject=subject, error=type(exc).__name__)


def send_email_by_type(
    background_tasks: BackgroundTasks,
    email_type: str,
    email_to: str,
    name: str,
    **extra: str,
) -> None:
    """Queue one of the known emails."""
    template_name, subject = EMAIL_TEMPLATES[email_type]
    context = {
        "name": name,
        "project_name": settings.PROJECT_NAME,
        "frontend_host": settings.FRONTEND_HOST,
        "subject": subject,
        **extra,
    }
    try:
        html = render_mjml_template(template_name, context)
    except Exception as exc:  # a broken template must not fail sign-in
        log.error("email.render_failed", template=template_name, error=str(exc))
        return
    background_tasks.add_task(_deliver, subject, email_to, html)


def render_report_email(competitor_name: str, content: str) -> str:
    """The report's Markdown inside the email layout, with all its text escaped."""
    # Replaced after the layout is built, so the report is never read as a
    # template. New each time, so no competitor name can contain it.
    marker = f"report-body-{uuid.uuid4().hex}"
    layout = render_mjml_template(
        "report.mjml",
        {
            "competitor_name": competitor_name,
            "project_name": settings.PROJECT_NAME,
            "body": marker,
        },
    )
    return layout.replace(marker, report_markdown.render(content))


async def send_report_email(
    email_to: str, competitor_name: str, content: str, idempotency_key: str
) -> None:
    """Raises ServiceError if the email was not accepted (R-REP-3)."""
    # Names saved before they were cleaned may hold characters that break the
    # layout. Line breaks are allowed there, but not in a subject header.
    competitor_name = remove_control_characters(competitor_name)
    subject = f"New report: {' '.join(competitor_name.split())}"
    try:
        html = render_report_email(competitor_name, content)
        await _send(subject, email_to, html, idempotency_key)
    except Exception as exc:  # template, configuration or provider
        raise ServiceError("Report email not sent") from exc


async def send_alert_email(
    email_to: str,
    competitor_name: str,
    signal_type: str,
    summary: str,
    source_url: str | None,
    idempotency_key: str,
) -> None:
    """Raises ServiceError if the email was not accepted. All text is escaped."""
    competitor_name = remove_control_characters(competitor_name)
    kind = signal_type.capitalize()
    subject = f"{kind} alert: {' '.join(competitor_name.split())}"
    context = {
        "competitor_name": competitor_name,
        "project_name": settings.PROJECT_NAME,
        "kind": kind,
        "summary": summary,
        "source_url": source_url,
    }
    try:
        html = render_mjml_template("alert.mjml", context)
        await _send(subject, email_to, html, idempotency_key)
    except Exception as exc:  # template, configuration or provider
        raise ServiceError("Alert email not sent") from exc


async def send_budget_alert_email(
    email_to: str,
    *,
    month: date,
    cost_usd: float,
    unpriced_calls: int,
    search_calls: int,
    firecrawl_credits: int,
    idempotency_key: str,
) -> None:
    """Raises ServiceError if the email was not accepted."""
    month_name = f"{month:%B %Y}"
    context = {
        "month_name": month_name,
        "project_name": settings.PROJECT_NAME,
        "cost": f"{cost_usd:,.2f}",
        "threshold": f"{settings.COST_ALERT_THRESHOLD:,.2f}",
        "budget": f"{settings.MONTHLY_BUDGET_USD:,.2f}",
        "unpriced_calls": unpriced_calls,
        "search_calls": search_calls,
        "firecrawl_credits": firecrawl_credits,
    }
    try:
        html = render_mjml_template("budget_alert.mjml", context)
        await _send(f"Cost alert: {month_name}", email_to, html, idempotency_key)
    except Exception as exc:  # template, configuration or provider
        raise ServiceError("Cost alert email not sent") from exc
