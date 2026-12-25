from django import template

register = template.Library()


@register.filter
def get_item(dictionary, key):
    return (dictionary or {}).get(key, 0)
