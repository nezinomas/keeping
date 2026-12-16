from django.utils.translation import gettext_lazy as _

from ..core.tabs import Tab, Tabs
from .apps import APP_NAME


class TransactionTab(Tab):
    app = APP_NAME


TABS = Tabs(
    TransactionTab("transactions", _("Transactions")),
    TransactionTab("sales", _("Fund sales")),
    TransactionTab("switches", _("Fund switches")),
    TransactionTab("accounts", _("Accounts")),
)
