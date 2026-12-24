from datetime import date

from django.utils.translation import gettext as _

from ...expenses.services.model_services import ExpenseModelService, with_row_urls
from ...users.models import User


class ExpandDayService:
    def __init__(self, user: User, date: date):
        self.user = user
        self.date = date
        self.data = self._get_expenses()

    def _get_expenses(self) -> list[dict]:
        service = ExpenseModelService(self.user)
        data = service.expenses_list(service.items().filter(date=self.date))

        return with_row_urls(data)

    def context(self) -> dict:
        return {
            "day": self.date.day,
            "object_list": self.data,
            "notice": _("No records on day %(day)s") % ({"day": f"{self.date:%F}"}),
        }
