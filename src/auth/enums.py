from enum import StrEnum


class UserRole(StrEnum):
    user = "user"
    admin = "admin"


class UserPlan(StrEnum):
    free = "free"
    paid = "paid"
