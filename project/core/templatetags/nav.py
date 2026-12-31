from django import template

from ..nav_sections import NAV_SECTIONS, NAV_SETTINGS

register = template.Library()


@register.simple_tag
def nav_sections(sometimes: list[str]):
    """The main menu's two groups, the second one's keys given, and Settings."""
    return {
        "often": [s for s in NAV_SECTIONS if s.key not in sometimes],
        "sometimes": [s for s in NAV_SECTIONS if s.key in sometimes],
        "settings": NAV_SETTINGS,
    }
