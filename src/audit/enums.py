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
