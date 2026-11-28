"""Data access for reports."""

from src.reports.models import Report
from src.repositories.base_repository import BaseRepository


class ReportRepository(BaseRepository[Report]):
    def __init__(self) -> None:
        super().__init__(Report)
