from src.exceptions import ARCIPError


class AdminEmailTaken(ARCIPError):
    message = "An admin with this email already exists"
    error_code = "admin_email_taken"


class AdminNotFound(ARCIPError):
    message = "No active admin has this email"
    error_code = "not_found"


class UserStateConflict(ARCIPError):
    """The user's account is not in a state this action applies to."""

    message = "The account is not in a state that allows this"
    error_code = "user_state_conflict"


class LastActiveSuperuser(ARCIPError):
    message = "This is the last active superuser. Use --force to deactivate it anyway"
    error_code = "last_active_superuser"
