from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.db.database import get_session
from src.profile.dependencies import get_profile_service
from src.profile.schemas import ProfileResponse, ProfileUpdate
from src.profile.service import ProfileService
from src.schemas import ApiResponse, ErrorResponse, ValidationErrorResponse

router = APIRouter()

CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]
Service = Annotated[ProfileService, Depends(get_profile_service)]

_errors = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    404: {"model": ErrorResponse, "description": "Profile not found"},
}


@router.get(
    "",
    response_model=ApiResponse[ProfileResponse],
    summary="Get my profile",
    description="Returns the signed-in user's profile.",
    responses=_errors,
)
async def get_profile(
    current_user: CurrentUser, session: Session, service: Service
) -> ApiResponse[ProfileResponse]:
    user = await service.get_profile(current_user.id, session)
    return ApiResponse(
        message="Profile retrieved", data=ProfileResponse.model_validate(user)
    )


@router.patch(
    "",
    response_model=ApiResponse[ProfileResponse],
    summary="Update my profile",
    description="Changes only the fields included in the request body.",
    responses={
        **_errors,
        422: {"model": ValidationErrorResponse, "description": "Validation error"},
    },
)
async def update_profile(
    body: ProfileUpdate, current_user: CurrentUser, session: Session, service: Service
) -> ApiResponse[ProfileResponse]:
    user = await service.update_profile(current_user, body, session)
    return ApiResponse(
        message="Profile updated", data=ProfileResponse.model_validate(user)
    )
