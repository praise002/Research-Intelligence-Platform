from pydantic import BaseModel, EmailStr, Field, field_validator

NAME_MAX_LENGTH = 50


class UserCreateOAuth(BaseModel):
    """A user created from an identity provider's profile. Any name is accepted."""

    first_name: str
    last_name: str = ""
    email: EmailStr
    auth_provider: str | None = None
    google_id: str | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def fit_name(cls, value: str) -> str:
        return value.strip()[:NAME_MAX_LENGTH].strip()

    @field_validator("email", mode="after")
    @classmethod
    def lowercase_email(cls, value: str) -> str:
        return value.lower()


class TokenPairData(BaseModel):
    access: str
    refresh: str


class LoginCodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=200)
