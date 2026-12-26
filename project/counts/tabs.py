from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _

from ..core.tabs import NamedReloadTab, Tabs
from .apps import APP_NAME


@dataclass(frozen=True)
class CountTab(NamedReloadTab):
    app = APP_NAME
    url_name: str


TABS = Tabs(
    CountTab("index", _("Overview"), "counts:tab_index"),
    CountTab("periodicity", _("Periodicity"), "counts:tab_periodicity"),
    CountTab("history", _("History"), "counts:tab_history"),
    CountTab("data", _("Data"), "counts:tab_data"),
)
