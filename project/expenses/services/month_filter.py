from dataclasses import dataclass
from datetime import date

from django.urls import reverse
from django.utils.translation import gettext as _

from ...core.lib.filter_line import FilterItem, month_items

MONTHS = tuple(str(month) for month in range(1, 13))
ALL = "all"


@dataclass(frozen=True)
class MonthFilter:
    value: str

    @classmethod
    def parse(cls, value: str, today: date) -> "MonthFilter":
        if value in (*MONTHS, ALL):
            return cls(value)
        return cls.at(today)

    @classmethod
    def at(cls, day: date) -> "MonthFilter":
        return cls(str(day.month))

    def url(self) -> str:
        return reverse("expenses:tab_data", args=[self.value])

    def lookup(self) -> dict:
        if self.value == ALL:
            return {}
        return {"date__month": int(self.value)}

    def first_day(self, year: int) -> date:
        month = 1
        if self.value != ALL:
            month = int(self.value)
        return date(year, month, 1)

    def items(self) -> list[FilterItem]:
        active = ()
        if self.value != ALL:
            active = {int(self.value)}
        return [
            *month_items(lambda month: MonthFilter(str(month)).url(), active),
            FilterItem(_("All records"), MonthFilter(ALL).url(), self.value == ALL),
        ]
