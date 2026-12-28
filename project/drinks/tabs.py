from collections.abc import Callable
from dataclasses import dataclass

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from ..core.tabs import Tab, Tabs
from .apps import APP_NAME
from .lib.drink_type_control import (
    DrinkTypeControl,
    DrinkTypeSelector,
    FixedDrinkTypeSelector,
    NoDrinkTypeSelector,
)


@dataclass(frozen=True)
class DrinkTab(Tab):
    app = APP_NAME
    control: Callable[[str], DrinkTypeControl]

    @property
    def url_name(self) -> str:
        return f"tab_{self.name}"

    def form_url(self, url_name: str):
        return reverse_lazy(url_name, kwargs={"tab": self.name})


# in the order the tab row draws them, which is the order arrow keys walk
TABS = Tabs(
    DrinkTab("index", _("Overview"), DrinkTypeSelector.for_type),
    DrinkTab("trends", _("Trends"), DrinkTypeSelector.for_type),
    DrinkTab("habits", _("Habits"), FixedDrinkTypeSelector.for_type),
    DrinkTab("risk", _("Risk"), FixedDrinkTypeSelector.for_type),
    DrinkTab("history", _("History"), DrinkTypeSelector.for_type),
    DrinkTab("data", _("Data"), NoDrinkTypeSelector.for_type),
)
