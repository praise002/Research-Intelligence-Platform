"""The action codes of the two audit logs (spec 009)."""

from enum import StrEnum


class UserAction(StrEnum):
    registered = "auth.registered"
    login = "auth.login"
    logout = "auth.logout"
    sessions_revoked = "auth.sessions_revoked"
    password_reset_completed = "auth.password_reset_completed"
    password_changed = "auth.password_changed"
    profile_updated = "profile.updated"
    competitor_created = "competitor.created"
    competitor_updated = "competitor.updated"
    competitor_deleted = "competitor.deleted"
    competitor_rediscovery_requested = "competitor.rediscovery_requested"
    research_requested = "research.requested"
    schedule_updated = "schedule.updated"
    report_rated = "report.rated"
    exported = "privacy.exported"
    deletion_requested = "privacy.deletion_requested"
    account_restored = "privacy.account_restored"


class AdminAction(StrEnum):
    login = "admin.login"
    logout = "admin.logout"
    sessions_revoked = "admin.sessions_revoked"
    password_changed = "admin.password_changed"
    report_read = "admin.report_read"
    created = "admin.created"
    deactivated = "admin.deactivated"
    password_reset = "admin.password_reset"
    user_disabled = "admin.user_disabled"
    user_enabled = "admin.user_enabled"
    user_sessions_revoked = "admin.user_sessions_revoked"
    user_password_reset_sent = "admin.user_password_reset_sent"
    user_deletion_requested = "admin.user_deletion_requested"
    user_deletion_cancelled = "admin.user_deletion_cancelled"
    user_plan_changed = "admin.user_plan_changed"
    user_runs_reset = "admin.user_runs_reset"
