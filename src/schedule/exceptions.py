from src.exceptions import UnprocessableEntity


class WeekdayNotAllowed(UnprocessableEntity):
    message = "day_of_week cannot be set on a daily schedule"
    error_code = "weekday_not_allowed"
