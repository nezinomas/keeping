from django import template

from ..nav_sections import NAV_OFTEN, NAV_SETTINGS, NAV_SOMETIMES

register = template.Library()


@register.simple_tag
def nav_sections():
    """The main menu's sections: its two lists, and each one by its key."""
    by_key = {
        section.key: section for section in (*NAV_OFTEN, *NAV_SOMETIMES, NAV_SETTINGS)
    }
    return {"often": NAV_OFTEN, "sometimes": NAV_SOMETIMES} | by_key
