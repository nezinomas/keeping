from abc import ABC, abstractmethod

from django.db.models import Aggregate, F, Max, Model, Q, QuerySet, Sum
from django.db.models.expressions import Combinable
from django.db.models.functions import Coalesce, ExtractYear
from django.db.models.functions.datetime import TruncBase

from ...users.models import User


class BaseModelService(ABC):
    def __init__(self, user: User):
        if not user:
            raise ValueError("User required")

        if not user.is_authenticated:
            raise ValueError("Authenticated user required")

        self.user = user

    @property
    def objects(self) -> QuerySet:
        """Returns a freshly constructed base queryset on every access."""
        return self.get_queryset()

    @abstractmethod
    def get_queryset(self) -> QuerySet: ...

    def items(self) -> QuerySet:
        return self.objects

    def all(self) -> QuerySet:
        return self.objects.all()

    def none(self) -> QuerySet:
        return self.objects.none()


class JournalTypeModelService(BaseModelService):
    """The types of `model` one journal names, its rows read with their journal."""

    model: type[Model]

    def get_queryset(self) -> QuerySet:
        return self.model.objects.select_related("journal").filter(
            journal=self.user.journal
        )


class ClosableOwnerModelService(JournalTypeModelService):
    """An Owner that closes (an Account, a Fund): open in a year, or closed before it,
    by `order`."""

    order: tuple[str, ...]

    def items(self) -> QuerySet:
        return self.items_in(self.user.selected_year())

    def items_in(self, year: int) -> QuerySet:
        return self.objects.filter(open_in("closed", year))

    def closed_before(self, year: int) -> QuerySet:
        return self.objects.filter(closed__lt=year).order_by(*self.order)


class DatedModelService(BaseModelService):
    """Rows read by year: by their date here, by their own column or rule where a
    service says so."""

    def year(self, year: int) -> QuerySet:
        return of_year(self.objects, year)


class YearRowModelService(DatedModelService):
    """Rows keyed by a `year` column (targets, plans)."""

    def year(self, year: int) -> QuerySet:
        return self.objects.filter(year=year)


class BalanceModelService(DatedModelService):
    """The Owners' balance rows, a row a year up to the last one the sync laid."""

    def year(self, year: int) -> QuerySet:
        """The rows of `year`; past the last laid year, the last row of each Owner open
        in it."""
        # an open Owner's last laid year holds no entry (the sync ends past them), so
        # its row reads the same in every year after it
        rows = self.objects
        last = rows.filter(year__lte=year).order_by("-year").values("year")[:1]
        still_open = open_in(f"{rows.model.owner_field}__closed", year)
        return rows.filter(still_open, year=last)


def open_in(closed: str, year: int) -> Q:
    """An Owner with no Close year (`closed`, the path to it), or not closed before
    `year`."""
    return Q(**{f"{closed}__isnull": True}) | Q(**{f"{closed}__gte": year})


def of_year(rows: QuerySet, year: int) -> QuerySet:
    """The rows dated in `year`."""
    return rows.filter(date__year=year)


def of_month(rows: QuerySet, year: int, month: int) -> QuerySet:
    """The rows dated in `month` of `year`."""
    return rows.filter(date__year=year, date__month=month)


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
