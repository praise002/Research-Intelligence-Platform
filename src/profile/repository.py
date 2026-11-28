from src.auth.models import User
from src.repositories.base_repository import BaseRepository


class ProfileRepository(BaseRepository[User]):
    def __init__(self) -> None:
        super().__init__(User)
