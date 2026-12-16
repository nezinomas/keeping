from django.db.models import OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from ...core.lib.table_columns import BORROW, BORROW_RETURN, LEND, LEND_RETURN
from ...core.mixins.sum import SumMixin
from ...core.services.model_services import DatedModelService, yearly_sums
from ...users.models import User
from .. import models

DebtType = models.Debt.DebtType


class _DebtTypeService(SumMixin, DatedModelService):
    # per Debt type: the account column its money fills, and the Index series it draws
    ACCOUNT_COLUMN: dict[DebtType, str]
    INDEX_COLUMN: dict[DebtType, str]

    def __init__(self, user: User, debt_type: DebtType):
        self.debt_type = debt_type

        super().__init__(user)

    def items(self):
        return self.objects

    def account_sums(self):
        """Per year and account, the money this Debt type brings in or takes out."""
        column = self.ACCOUNT_COLUMN[self.debt_type]
        return yearly_sums(self.objects, "account", **{column: Sum("price")})

    def sum_by_month(self, year: int):
        return self.month_sum(self.objects, year).annotate(
            title=Value(self.INDEX_COLUMN[self.debt_type])
        )


class DebtModelService(_DebtTypeService):
    ACCOUNT_COLUMN = {DebtType.BORROW: "incomes", DebtType.LEND: "expenses"}
    INDEX_COLUMN = {DebtType.BORROW: BORROW, DebtType.LEND: LEND}

    def get_queryset(self):
        return models.Debt.objects.select_related("account").filter(
            journal=self.user.journal, debt_type=self.debt_type
        )

    def open_items(self):
        return self.objects.filter(closed=False)

    @classmethod
    def sync_returned(cls, journal_id: int, debt_type: DebtType):
        returns = (
            models.DebtReturn.objects.filter(debt=OuterRef("pk"))
            .order_by()
            .values("debt")
            .annotate(total=Sum("price"))
            .values("total")
        )
        # update(), not save(): no account source reads `returned`, so no second sync
        models.Debt.objects.filter(journal_id=journal_id, debt_type=debt_type).update(
            returned=Coalesce(Subquery(returns), 0)
        )

    def year(self, year: int):
        return self.objects.filter(
            Q(date__year=year) | (Q(date__year__lt=year) & Q(closed=False))
        )

    def sum_all(self):
        return self.open_items().aggregate(
            debt=Coalesce(Sum("price"), 0), debt_return=Coalesce(Sum("returned"), 0)
        )


class DebtReturnModelService(_DebtTypeService):
    ACCOUNT_COLUMN = {DebtType.LEND: "incomes", DebtType.BORROW: "expenses"}
    INDEX_COLUMN = {DebtType.BORROW: BORROW_RETURN, DebtType.LEND: LEND_RETURN}

    def get_queryset(self):
        return models.DebtReturn.objects.select_related("account", "debt").filter(
            debt__journal=self.user.journal, debt__debt_type=self.debt_type
        )

    def year(self, year: int):
        return self.objects.filter(date__year=year)

    def of_open_debts(self):
        return self.objects.filter(debt__closed=False)

    def total_returned_for_debt(self, debt: models.Debt) -> int:
        return self._total(self.objects.filter(debt=debt))

    def total_returned_for_debt_but(
        self, debt: models.Debt, debt_return: models.DebtReturn
    ) -> int:
        """What came back on `debt` but `debt_return`, the one being edited."""
        return self._total(self.objects.filter(debt=debt).exclude(pk=debt_return.pk))

    @staticmethod
    def _total(returns) -> int:
        return returns.aggregate(total=Coalesce(Sum("price"), 0))["total"]
