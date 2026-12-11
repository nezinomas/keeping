from ...core.lib.translation import MONTHS


class MonthMixin:
    def get_month(self) -> int:
        month = self.request.user.month
        if self.kwargs.get("month", 0) in MONTHS:
            month = self.kwargs["month"]
        return month

    def set_month(self):
        month = self.get_month()
        user = self.request.user
        if month != user.month:
            user.month = month
            user.save(update_fields=["month"])
