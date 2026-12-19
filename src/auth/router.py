"""
HTTP layer for sign-in. Routes validate input, call one service method and wrap
the result.
"""

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status
from fastapi.responses import RedirectResponse
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth import schema_examples as docs
from src.auth.config import auth_settings
from src.auth.dependencies import (
    get_auth_service,
    get_current_user,
    get_google_user,
    get_password_service,
    get_redis,
    valid_refresh_token,
)
from src.auth.exceptions import GoogleAuthenticationFailed, UserNotActive
from src.auth.models import User
from src.auth.oauth_config import oauth
from src.auth.password_service import RESET, VERIFY, EmailedCode, PasswordService
from src.auth.redis import RedisService
from src.auth.schemas import (
    ChangePasswordRequest,
    CodeRequest,
    EmailRequest,
    LoginCodeRequest,
    LoginRequest,
    RegisterData,
    RegisterRequest,
    ResetPasswordRequest,
    ResetTokenData,
    TokenPairData,
    VerifyEmailRequest,
)
from src.auth.service import AuthService
from src.config import settings
from src.db.database import get_session
from src.mail import send_email_by_type
from src.rate_limit import rate_limit
from src.schemas import ApiResponse, ErrorResponse, ValidationErrorResponse

router = APIRouter()
limited = Depends(rate_limit("auth"))

Service = Annotated[AuthService, Depends(get_auth_service)]
Redis = Annotated[RedisService, Depends(get_redis)]
Passwords = Annotated[PasswordService, Depends(get_password_service)]
Session = Annotated[AsyncSession, Depends(get_session)]

CODE_SENT = "If the account can receive a code, one has been sent"
CODE_TEMPLATES = {VERIFY: "verify_email", RESET: "password_reset"}


def _limit(scope: str, limit: int = 5):
    return Depends(rate_limit(scope, limit))


def _errors(**codes: str) -> dict:
    """Keyword names are `_<status>`."""
    responses = {
        int(status_code[1:]): {"model": ErrorResponse, "description": description}
        for status_code, description in codes.items()
    }
    responses.setdefault(
        422, {"model": ValidationErrorResponse, "description": "Validation error"}
    )
    responses[429] = {"model": ErrorResponse, "description": "Too many requests"}
    return responses


def _email_code(
    background_tasks: BackgroundTasks, purpose: str, sent: EmailedCode | None
) -> None:
    if sent:
        send_email_by_type(
            background_tasks,
            CODE_TEMPLATES[purpose],
            sent.email,
            sent.name,
            code=sent.code,
        )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[RegisterData],
    summary="Register with a password",
    description="Create an account and email it a 6-digit verification code.",
    responses=_errors(_409="An account with this email already exists"),
    dependencies=[_limit("register")],
)
async def register(
    body: RegisterRequest,
    background_tasks: BackgroundTasks,
    session: Session,
    service: Passwords,
    redis: Redis,
) -> ApiResponse[RegisterData]:
    sent = await service.register(body, session, redis)
    _email_code(background_tasks, VERIFY, sent)
    return ApiResponse(
        message="Account created. Check your email for the verification code",
        data=RegisterData(email=body.email),
    )


@router.post(
    "/verify-email",
    response_model=ApiResponse[TokenPairData],
    summary="Verify an email address",
    description=(
        "Exchange the emailed code for tokens. Send the password chosen at "
        "registration too."
    ),
    responses=_errors(_400="Invalid or expired code, or wrong password"),
    dependencies=[_limit("verify", 20)],
)
async def verify_email(
    body: VerifyEmailRequest,
    background_tasks: BackgroundTasks,
    session: Session,
    service: Passwords,
    redis: Redis,
) -> ApiResponse[TokenPairData]:
    user, tokens = await service.verify_email(body, session, redis)
    send_email_by_type(background_tasks, "welcome", user.email, user.first_name)
    return ApiResponse(message="Email verified", data=tokens)


@router.post(
    "/resend-otp",
    response_model=ApiResponse[None],
    summary="Resend the verification code",
    description=(
        "At most 3 resends an hour, 2 minutes apart. The answer is the same "
        "whether or not anything was sent."
    ),
    responses=_errors(),
    dependencies=[_limit("resend")],
)
async def resend_otp(
    body: EmailRequest,
    background_tasks: BackgroundTasks,
    session: Session,
    service: Passwords,
    redis: Redis,
) -> ApiResponse[None]:
    sent = await service.resend_code(body.email, session, redis)
    _email_code(background_tasks, VERIFY, sent)
    return ApiResponse(message=CODE_SENT)


@router.post(
    "/login",
    response_model=ApiResponse[TokenPairData],
    summary="Sign in with a password",
    description="Exchange an email and password for tokens.",
    responses=_errors(
        _401="Wrong email or password",
        _403="Email not verified, or account disabled",
    ),
    dependencies=[_limit("login")],
)
async def login(
    body: LoginRequest, session: Session, service: Passwords, redis: Redis
) -> ApiResponse[TokenPairData]:
    tokens = await service.login(body.email, body.password, session, redis)
    return ApiResponse(message="Signed in successfully", data=tokens)


@router.post(
    "/forgot-password",
    response_model=ApiResponse[None],
    summary="Ask for a password reset code",
    description="The answer is the same whether or not the account exists.",
    responses=_errors(),
    dependencies=[_limit("forgot")],
)
async def forgot_password(
    body: EmailRequest,
    background_tasks: BackgroundTasks,
    session: Session,
    service: Passwords,
    redis: Redis,
) -> ApiResponse[None]:
    sent = await service.forgot(body.email, session, redis)
    _email_code(background_tasks, RESET, sent)
    return ApiResponse(message=CODE_SENT)


@router.post(
    "/verify-reset-otp",
    response_model=ApiResponse[ResetTokenData],
    summary="Check a password reset code",
    description="Exchange the code for a reset token that works once, for 10 minutes.",
    responses=_errors(_400="Invalid or expired code"),
    dependencies=[_limit("verify", 20)],
)
async def verify_reset_otp(
    body: CodeRequest, session: Session, service: Passwords, redis: Redis
) -> ApiResponse[ResetTokenData]:
    token = await service.verify_reset_code(body.email, body.otp, session, redis)
    return ApiResponse(
        message="Code accepted. Set a new password",
        data=ResetTokenData(reset_token=token),
    )


@router.post(
    "/reset-password",
    response_model=ApiResponse[None],
    summary="Set a new password",
    description="Uses the reset token. Every session of the account ends.",
    responses=_errors(_401="Invalid, expired or used reset token"),
    dependencies=[_limit("reset")],
)
async def reset_password(
    body: ResetPasswordRequest, session: Session, service: Passwords, redis: Redis
) -> ApiResponse[None]:
    await service.reset(body.reset_token, body.new_password, session, redis)
    return ApiResponse(message="Password reset. Sign in with the new password")


@router.post(
    "/change-password",
    response_model=ApiResponse[TokenPairData],
    summary="Change the password",
    description=(
        "Needs the current password. Other sessions end and a new token pair is "
        "returned."
    ),
    responses=_errors(
        _401="Not authenticated", _422="Validation error or wrong current password"
    ),
    dependencies=[_limit("change")],
)
async def change_password(
    body: ChangePasswordRequest,
    user: Annotated[User, Depends(get_current_user)],
    session: Session,
    service: Passwords,
    redis: Redis,
) -> ApiResponse[TokenPairData]:
    tokens = await service.change(
        user, body.current_password, body.new_password, session, redis
    )
    return ApiResponse(message="Password changed", data=tokens)


@router.post(
    "/token/refresh",
    response_model=ApiResponse[TokenPairData],
    summary="Refresh tokens",
    description="Exchange a refresh token for a new pair. Each token works once.",
    responses=docs.REFRESH_TOKEN_RESPONSES,
    dependencies=[limited],
)
async def refresh_token(
    token_data: Annotated[dict, Depends(valid_refresh_token)],
    session: Annotated[AsyncSession, Depends(get_session)],
    service: Service,
    redis: Redis,
) -> ApiResponse[TokenPairData]:
    tokens = await service.refresh(token_data, session, redis)
    return ApiResponse(message="Token refreshed successfully", data=tokens)


@router.post(
    "/token/exchange",
    response_model=ApiResponse[TokenPairData],
    summary="Collect tokens after sign-in",
    description="Trade the one-time code from the sign-in redirect for tokens.",
    responses=docs.EXCHANGE_RESPONSES,
    dependencies=[limited],
)
async def exchange_login_code(
    body: LoginCodeRequest, service: Service, redis: Redis
) -> ApiResponse[TokenPairData]:
    tokens = await service.exchange_login_code(body.code, redis)
    return ApiResponse(message="Signed in successfully", data=tokens)


@router.post(
    "/logout",
    response_model=ApiResponse[None],
    summary="Sign out of this device",
    description=(
        "End the session of the refresh token in the Authorization header. Its "
        "access tokens stop working at once."
    ),
    responses=docs.LOGOUT_RESPONSES,
)
async def logout(
    token_data: Annotated[dict, Depends(valid_refresh_token)],
    session: Session,
    service: Service,
    redis: Redis,
) -> ApiResponse[None]:
    await service.logout(token_data, session, redis)
    return ApiResponse(message="Logged out successfully")


@router.post(
    "/logout/all",
    response_model=ApiResponse[None],
    summary="Sign out everywhere",
    description="End every session of the signed-in user.",
    responses=docs.LOGOUT_ALL_RESPONSES,
)
async def logout_all(
    user: Annotated[User, Depends(get_current_user)],
    session: Session,
    service: Service,
    redis: Redis,
) -> ApiResponse[None]:
    await service.logout_all(user, session, redis)
    return ApiResponse(message="Logged out of all devices successfully")


@router.get(
    "/google",
    status_code=status.HTTP_302_FOUND,
    summary="Sign in with Google",
    description=(
        "Redirects the browser to Google. Open the URL directly in a browser; "
        "Swagger UI cannot follow it."
    ),
    responses=docs.GOOGLE_RESPONSES,
    dependencies=[limited],
)
async def google_auth(request: Request):
    return await oauth.google.authorize_redirect(
        request, auth_settings.GOOGLE_REDIRECT_URI
    )


@router.get("/google/callback", include_in_schema=False, dependencies=[limited])
async def google_auth_callback(
    background_tasks: BackgroundTasks,
    profile: Annotated[dict, Depends(get_google_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    service: Service,
    redis: Redis,
):
    """A browser is waiting here, so failures go back to the app too."""
    try:
        result = await service.sign_in_with_google(profile, session, redis)
    except (GoogleAuthenticationFailed, UserNotActive) as exc:
        query = urlencode({"error": exc.error_code})
    else:
        if result.is_new:
            send_email_by_type(
                background_tasks, "welcome", result.user.email, result.user.first_name
            )
        query = urlencode({"code": result.code, "is_new": str(result.is_new).lower()})
    return RedirectResponse(f"{settings.FRONTEND_CALLBACK_URL}?{query}")
