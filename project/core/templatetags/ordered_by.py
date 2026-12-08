from django import template

register = template.Library()


@register.filter
def ordered_by(url, key):
    joint = "&" if "?" in url else "?"
    return f"{url}{joint}order={key}"
