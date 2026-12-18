from django import template

from ..lib.convert_price import int_cents_to_float

register = template.Library()


@register.filter
def price(value):
    return int_cents_to_float(value)


@register.filter
def sub(a, b):
    return a - b
