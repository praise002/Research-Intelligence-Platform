from src.exceptions import ARCIPError


class NotAuthenticated(ARCIPError):
    message = "Not authenticated"
    error_code = "unauthorized"


class InvalidToken(ARCIPError):
    message = "Invalid token or token expired"
    error_code = "invalid_token"


class AccessTokenRequired(ARCIPError):
    message = "Please provide a valid access token"
    error_code = "access_token_required"


class RefreshTokenRequired(ARCIPError):
    message = "Please provide a valid refresh token"
    error_code = "refresh_token_required"


class UserNotActive(ARCIPError):
    message = "Your account has been disabled. Please contact support for assistance"
    error_code = "forbidden"


class GoogleAuthenticationFailed(ARCIPError):
    message = "Google authentication failed"
    error_code = "google_auth_failed"


class InvalidLoginCode(ARCIPError):
    message = "This sign-in code is invalid or has expired"
    error_code = "invalid_login_code"
