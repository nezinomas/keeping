from django.utils.translation import gettext_lazy as _

from ..core.tabs import Tab, Tabs
from .apps import APP_NAME


class CountTab(Tab):
    app = APP_NAME

    @property
    def url_name(self) -> str:
        return f"{self.app}:tab_{self.name}"

    @property
    def reload_trigger(self) -> str:
        return f"reload{self.name.title()}"


TABS = Tabs(
    CountTab("index", _("Overview")),
    CountTab("periodicity", _("Periodicity")),
    CountTab("history", _("History")),
    CountTab("data", _("Data")),
)
