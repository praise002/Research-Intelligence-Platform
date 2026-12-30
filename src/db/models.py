"""
This file serves as an aggregation point for all SQLAlchemy models across the application.
Alembic uses this file to detect schema changes when generating migrations.

Import every model from each of your application's 'models.py' files here.
"""

from src.admin.models import AdminUser
from src.alerts.models import Alert, ScanSource
from src.audit.models import AdminAuditLog, AuditLog
from src.auth.models import User
from src.competitors.models import Competitor, CompetitorSource
from src.costs.models import MonthlyUsage
from src.products.models import Product
from src.reports.models import Feedback, Report
from src.research.models import Job, JobCheckpoint, QueryCacheEntry, SourceEmbedding
from src.schedule.models import Schedule

__all__ = [
    "User",
    "AdminUser",
    "AuditLog",
    "AdminAuditLog",
    "Product",
    "Competitor",
    "CompetitorSource",
    "Alert",
    "ScanSource",
    "Report",
    "Feedback",
    "Job",
    "JobCheckpoint",
    "Schedule",
    "SourceEmbedding",
    "QueryCacheEntry",
    "MonthlyUsage",
]
