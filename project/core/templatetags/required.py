from django import template

register = template.Library()


@register.filter
def required(value, name):
    # keeping's <c-vars> give every name a default, so a value a caller left out
    # arrives as ""
    if not value:
        raise ValueError(f"the template value {name} is empty")

    return value
