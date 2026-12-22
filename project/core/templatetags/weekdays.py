from datetime import date

from django import template
from django.utils.functional import Promise

from ..lib.translation import WEEKDAY_ABBREVIATIONS

register = template.Library()


@register.filter
def weekday_abbreviation(day: date) -> Promise:
    return WEEKDAY_ABBREVIATIONS[day.weekday()]
