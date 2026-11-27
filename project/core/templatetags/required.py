from django import template

register = template.Library()


@register.filter
def required(value):
    # a cotton var needs a default, so an attribute a caller left out arrives empty
    if not value:
        raise ValueError("a required template value is empty")

    return value
