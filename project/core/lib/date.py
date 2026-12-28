import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from dateutil.relativedelta import relativedelta

from ...users.models import User
from .year_boundary import YearBoundary


def current_day(year: int, month: int, today: date) -> int:
    if today.year == year and today.month == month:
        return today.day

    return calendar.monthrange(year, month)[1]


def year_month_list(year: int) -> list[date]:
    return [date(year, i, 1) for i in range(1, 13)]


def monthnames() -> list[str]:
    return [x.lower() for x in calendar.month_name[1:]]


def latest_year(today: date) -> int:
    return today.year + 1


def years(user: User, today: date) -> list[int]:
    return list(range(user.journal.first_record.year, latest_year(today) + 1))


def years_to_date(user: User, today: date) -> list[int]:
    return list(range(user.journal.first_record.year, today.year + 1))


def set_date_with_user_year(user: User, today: date) -> datetime:
    year = user.selected_year()
    day = min(today.day, calendar.monthrange(year, today.month)[1])

    return datetime(year, today.month, day)


def last_months_window(today: date, months: int) -> tuple[date, date]:
    """The `months` whole months before `today`'s, first day to last."""
    month_start = today.replace(day=1)
    return (month_start - relativedelta(months=months), month_start - timedelta(days=1))


def ydays(year: int) -> int:
    return 366 if calendar.isleap(year) else 365


@dataclass(frozen=True)
class YearCover:
    year: int
    days: range
    today: int


def year_cover(today: date) -> YearCover:
    """Today's year, its days counted from 1, and which of them today is."""
    return YearCover(
        year=today.year,
        days=range(1, ydays(today.year) + 1),
        today=YearBoundary(today.year, today).days_elapsed,
    )
