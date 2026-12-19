from fastapi import FastAPI, status

from src.admin.exceptions import UserStateConflict
from src.errors import register_handlers


def register_admin_error_handlers(app: FastAPI) -> None:
    register_handlers(app, {UserStateConflict: status.HTTP_409_CONFLICT})
