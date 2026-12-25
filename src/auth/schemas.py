from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from src.auth.passwords import MAX_LENGTH, MIN_LENGTH, check_strength

NAME_MAX_LENGTH = 50


class UserCreateOAuth(BaseModel):
    """A user created from an identity provider's profile. Any name is accepted."""

    first_name: str
    last_name: str = ""
    email: EmailStr
    auth_provider: str | None = None
    google_id: str | None = None
    is_email_verified: bool = True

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


class SignInData(TokenPairData):
    """What a sign-in returns; `restored` is true when it ended a pending deletion."""

    restored: bool = False


class LoginCodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=200)


NewPassword = Annotated[
    str,
    Field(min_length=MIN_LENGTH, max_length=MAX_LENGTH),
    AfterValidator(check_strength),
]
# Not checked against the rules: they may have changed since it was chosen.
Password = Annotated[str, Field(min_length=1, max_length=MAX_LENGTH)]


class EmailRequest(BaseModel):
    email: EmailStr

    @field_validator("email", mode="after")
    @classmethod
    def lowercase_email(cls, value: str) -> str:
        return value.lower()


class RegisterRequest(EmailRequest):
    first_name: str = Field(max_length=NAME_MAX_LENGTH)
    last_name: str = Field(default="", max_length=NAME_MAX_LENGTH)
    password: NewPassword

    @field_validator("first_name", "last_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("first_name")
    @classmethod
    def require_first_name(cls, value: str) -> str:
        if not value:
            raise ValueError("This field cannot be empty")
        return value


class RegisterData(BaseModel):
    email: EmailStr


class CodeRequest(EmailRequest):
    otp: int = Field(ge=100_000, le=999_999, examples=[123456])


class VerifyEmailRequest(CodeRequest):
    # The one chosen at registration, so a code cannot activate anyone else's.
    password: Password


class LoginRequest(EmailRequest):
    password: Password


class ResetTokenData(BaseModel):
    reset_token: str


class NewPasswordRequest(BaseModel):
    new_password: NewPassword
    confirm_new_password: str = Field(max_length=MAX_LENGTH)

    @model_validator(mode="after")
    def passwords_match(self) -> Self:
        if self.new_password != self.confirm_new_password:
            raise ValueError("New password and confirm password do not match")
        return self


class ResetPasswordRequest(NewPasswordRequest):
    reset_token: str = Field(min_length=1, max_length=200)


class ChangePasswordRequest(NewPasswordRequest):
    current_password: Password
