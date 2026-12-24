from datetime import date

from ....core.lib.money_cells import rounded
from ....core.lib.year_boundary import YearBoundary
from ....users.models import User
from ..index.presenters import YearStripFigure, year_strip_rows
from .calculators import ForecastCalculator
from .dtos import ForecastDataDTO
from .providers import ForecastDataProvider

# a figure in cents, its half cent rounded away from zero, as the page rounds one
WHOLE_CENTS = "0g"


def load_service(user: User, year: int, today: date) -> list[YearStripFigure]:
    data = ForecastDataProvider(user, year).get_forecast_data()
    # rounded once: a median can end in half a cent, and the end adds up with it
    balance = int(rounded(_change(data, YearBoundary(year, today)), WHOLE_CENTS))

    return year_strip_rows(year, data.beginning, data.beginning + balance, balance)


def _change(data: ForecastDataDTO, boundary: YearBoundary) -> float:
    """How far the year moves the accounts' money: as it happened once finished, else
    as forecast, a Coming year from its January."""
    if not (boundary.is_current or boundary.is_coming):
        return data.happened(12)

    return ForecastCalculator(max(boundary.months_elapsed, 1), data).forecast()
