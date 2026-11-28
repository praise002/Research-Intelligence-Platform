"""
Transactional email: Resend in production, SMTP locally.

Sending is best effort: a template, configuration or provider failure is logged
and never fails the request that triggered it.
"""

import asyncio

import jinja2
import resend
from fastapi import BackgroundTasks
from fastapi_mail import FastMail, MessageSchema, MessageType
from mjml import mjml2html

from src.auth.config import TEMPLATE_DIR, conf
from src.config import settings
from src.custom_logging import get_logger

log = get_logger(__name__)

templates_env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(TEMPLATE_DIR), autoescape=True
)

resend.api_key = settings.RESEND_API_KEY

EMAIL_TEMPLATES = {
    "welcome": ("welcome_message.mjml", "Account Verified"),
    "test": ("test_email.mjml", "Test Email"),
}


def render_mjml_template(template_name: str, context: dict) -> str:
    """Render the template with Jinja, then compile the MJML to HTML."""
    mjml_content = templates_env.get_template(template_name).render(**context)
    return mjml2html(mjml_content)


async def _deliver(subject: str, email_to: str, html: str) -> None:
    try:
        if settings.ENVIRONMENT == "production":
            await asyncio.to_thread(
                resend.Emails.send,
                {
                    "from": settings.RESEND_FROM_EMAIL,
                    "to": email_to,
                    "subject": subject,
                    "html": html,
                },
            )
        else:
            message = MessageSchema(
                subject=subject,
                recipients=[email_to],  # type: ignore
                body=html,
                subtype=MessageType.html,
            )
            await FastMail(conf).send_message(message)
    except Exception as exc:  # any provider failure; the request already succeeded
        log.error("email.delivery_failed", subject=subject, error=str(exc))


def send_email_by_type(
    background_tasks: BackgroundTasks, email_type: str, email_to: str, name: str
) -> None:
    """Queue one of the known emails."""
    template_name, subject = EMAIL_TEMPLATES[email_type]
    context = {
        "name": name,
        "project_name": settings.PROJECT_NAME,
        "frontend_host": settings.FRONTEND_HOST,
    }
    try:
        html = render_mjml_template(template_name, context)
    except Exception as exc:  # a broken template must not fail sign-in
        log.error("email.render_failed", template=template_name, error=str(exc))
        return
    background_tasks.add_task(_deliver, subject, email_to, html)
