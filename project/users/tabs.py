from django.utils.translation import gettext_lazy as _

from ..core.tabs import NamedReloadTab, Tab, Tabs
from .apps import APP_NAME


class SettingsTab(Tab):
    app = APP_NAME


class SettingsFormTab(NamedReloadTab, SettingsTab):
    # the header's Add menu sends `reload`, which would redraw a half-typed form
    pass


TABS = Tabs(
    SettingsFormTab("journal", _("Journal settings")),
    SettingsTab("users", _("Users")),
    SettingsFormTab("unnecessary", _("Unnecessary expenses")),
)
