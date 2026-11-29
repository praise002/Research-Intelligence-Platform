"""Small text helpers shared by domains."""

import re

# Characters XML does not allow, which the email layout (MJML) cannot hold.
# Tabs and line breaks are allowed and kept.
_NOT_ALLOWED_IN_XML = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]"
)


def remove_control_characters(text: str) -> str:
    return _NOT_ALLOWED_IN_XML.sub("", text)
