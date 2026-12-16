from abc import ABC, abstractmethod
from typing import Generic, TypeVar

from django.db.models import Aggregate, F, Max, Model, QuerySet, Sum
from django.db.models.expressions import Combinable
from django.db.models.functions import Coalesce, ExtractYear
from django.db.models.functions.datetime import TruncBase

from ...users.models import User

_QS = TypeVar("_QS")


class BaseModelService(ABC, Generic[_QS]):
    def __init__(self, user: User):
        if not user:
            raise ValueError("User required")

        if not user.is_authenticated:
            raise ValueError("Authenticated user required")

        self.user = user

    @property
    def objects(self) -> _QS:
        """Returns a freshly constructed base queryset on every access."""
        return self.get_queryset()

    @abstractmethod
    def get_queryset(self) -> _QS: ...

    @abstractmethod
    def items(self) -> _QS: ...


class JournalTypeModelService(BaseModelService[_QS]):
    """The types of `model` one journal names, its rows read with their journal."""

    model: type[Model]

    def get_queryset(self) -> _QS:
        return self.model.objects.select_related("journal").filter(
            journal=self.user.journal
        )

    def items(self) -> _QS:
        return self.objects


class DatedModelService(BaseModelService[_QS]):
    @abstractmethod
    def year(self, year: int) -> _QS: ...


def max_year(*rows: tuple[QuerySet, Combinable]) -> int:
    """The latest year of (queryset, year expression) pairs, one query each; 0 when
    none has a row."""
    return max(qs.aggregate(year=Coalesce(Max(year), 0))["year"] for qs, year in rows)


def yearly_sums(objects: QuerySet, owner: str, **sums: Aggregate) -> QuerySet:
    """The `sums` per year and `owner` (the Owner's foreign key), the rows a balance
    table reads: {"year", "category_id", **sums}."""
    return (
        objects.annotate(year=ExtractYear("date"))
        .values("year", category_id=F(owner))
        .annotate(**sums)
        .order_by("year", "category_id")
    )


def period_sums(
    objects: QuerySet, period: type[TruncBase], *by: str, **sums: Aggregate
) -> QuerySet:
    """The `sums` per `period` of the date (and per each field of `by`), oldest
    first: {"period", *by, **sums}."""
    # `date` names a model field, so the truncation groups under another name
    return (
        objects.annotate(period=period("date"))
        .values("period", *by)
        .annotate(**sums)
        .order_by("period")
    )


def sums_by_type(
    objects: QuerySet, period: type[TruncBase], type_field: str
) -> QuerySet:
    """The price per `period` of the date and type (`type_field`, its foreign key), by
    the type's title: {"date", "sum", "title"}."""
    return (
        period_sums(objects, period, type_field, sum=Sum("price"))
        .annotate(title=F(f"{type_field}__title"), date=F("period"))
        .order_by(f"{type_field}__title", "date")
        .values("date", "sum", "title")
    )


def profit_sums(objects: QuerySet, **by: Combinable) -> QuerySet:
    """Balance rows' sums per year (and per each of `by`), over the rows that show
    a profit: {"year", "incomes", "profit", "total", "fee", *by}."""
    return (
        objects.filter(objects.model.shows_profit_q())
        .values("year", **by)
        .annotate(
            incomes=Sum("incomes"),
            profit=Sum("profit_sum"),
            total=Sum("market_value"),
            fee=Sum("fee"),
        )
        .order_by("year")
        .values("year", "incomes", "profit", "total", "fee", *by)
    )
