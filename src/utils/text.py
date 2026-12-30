"""Small text helpers shared by domains."""

import re

from pydantic import HttpUrl

# Characters XML does not allow, which the email layout (MJML) cannot hold.
# Tabs and line breaks are allowed and kept.
_NOT_ALLOWED_IN_XML = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]"
)


def remove_control_characters(text: str) -> str:
    return _NOT_ALLOWED_IN_XML.sub("", text)


def clean_name(value: str) -> str:
    value = remove_control_characters(value).strip()
    if not value:
        raise ValueError("Name cannot be blank")
    return value


def clean_web_address(value: str) -> str:
    """Adds https:// when no scheme is given, so grey.com becomes https://grey.com."""
    value = value.strip().rstrip("/")
    if not value:
        raise ValueError("URL cannot be blank")
    if not value.startswith(("http://", "https://")):
        value = f"https://{value}"
    try:
        HttpUrl(value)
    except ValueError as exc:
        raise ValueError(
            "Please provide a valid URL e.g. grey.com or https://grey.com"
        ) from exc
    return value
