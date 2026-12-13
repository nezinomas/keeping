from datetime import date

from django import template

from ..lib.translation import WEEKDAY_ABBREVIATIONS

register = template.Library()


@register.filter
def weekday_abbreviation(day: date) -> str:
    return str(WEEKDAY_ABBREVIATIONS[day.weekday()])
