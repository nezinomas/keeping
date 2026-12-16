from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from ..core.tabs import Tab, Tabs
from .apps import APP_NAME

YEAR = "year"
ALL_RECORDS = "all"


class BookTab(Tab):
    app = APP_NAME


class BookDataTab(BookTab):
    @property
    def url(self) -> str:
        return reverse("books:tab_data", kwargs={"scope": YEAR})


TABS = Tabs(BookTab("index", _("Overview")), BookDataTab("data", _("Book list")))
