from datetime import date

from ....users.models import User
from ..index.presenters import YearStripFigure, year_strip_rows
from .calculators import ForecastCalculator
from .providers import ForecastDataProvider


def get_month(year: int, today: date) -> int:
    if year > today.year:
        return 1

    return 12 if year < today.year else today.month


def load_service(user: User, year: int, today: date) -> list[YearStripFigure]:
    month = get_month(year, today)

    provider = ForecastDataProvider(user, year)
    forecast_data = provider.get_forecast_data()

    forecast_value = ForecastCalculator(month, forecast_data).forecast()

    beginning = provider.get_beginning_balance()

    return year_strip_rows(year, beginning, beginning + forecast_value, forecast_value)
