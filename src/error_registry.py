from fastapi import FastAPI

from src.admin.errors import register_admin_error_handlers
from src.auth.errors import register_auth_error_handlers
from src.competitors.errors import register_competitor_error_handlers
from src.errors import register_global_error_handlers
from src.jobs.errors import register_job_error_handlers
from src.products.errors import register_product_error_handlers
from src.reports.errors import register_report_error_handlers


def register_all_error_handlers(app: FastAPI) -> None:
    register_admin_error_handlers(app)
    register_auth_error_handlers(app)
    register_competitor_error_handlers(app)
    register_job_error_handlers(app)
    register_product_error_handlers(app)
    register_report_error_handlers(app)
    register_global_error_handlers(app)  # always last
