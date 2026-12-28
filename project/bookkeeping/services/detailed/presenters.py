from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType

from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from ....core.lib.table_order import Column, TableOrder
from ....core.lib.translation import MONTH_ABBREVIATIONS, month_names
from ....users.models import User
from .builders import DetailedTableBuilder
from .dtos import DetailedDto
from .providers import DetailedDataProvider

MONTHS = tuple(str(month) for month in range(1, 13))

ORDER = TableOrder(
    columns=(
        Column("title", label=gettext_lazy("Title")),
        *(
            Column(key, descending=True, label=abbr)
            for key, abbr in MONTH_ABBREVIATIONS
        ),
        Column("total_col", descending=True, label=gettext_lazy("Total")),
    ),
    default="total_col",
)
# a Type table's own order in the Tab's url: `order-maistas=title`
TABLE_ORDER_PREFIX = "order-"


@dataclass(frozen=True)
class SortControl:
    """Išsamiau's Sort control: the name, Viso and today's month as picks, the other
    eleven months in a list."""

    picks: tuple[Column, ...]
    months: tuple[Column, ...]

    @classmethod
    def of(cls, month_of_today: int) -> "SortControl":
        title, *months, total = ORDER.columns
        return cls(
            picks=(
                title,
                total,
                replace(months[month_of_today - 1], label=_("This month")),
            ),
            months=tuple(
                replace(column, label=name)
                for column, name in zip(months, month_names().values(), strict=True)
                if column.key != str(month_of_today)
            ),
        )


def table_orders(params: Mapping[str, str]) -> dict[str, str]:
    """The order each Type table asks for, by its slug."""
    return {
        name.removeprefix(TABLE_ORDER_PREFIX): order
        for name, order in params.items()
        if name.startswith(TABLE_ORDER_PREFIX)
    }


def build_context(
    title: str, url_title: str, dto: DetailedDto, year: int, order: str, url: str = ""
) -> dict:
    if not dto.data:
        return {}

    builder = DetailedTableBuilder(dto, year)
    ordered = ORDER.sort(order, builder.table, values=lambda row: row)

    return {
        "title": title,
        "url_title": url_title,
        "url": url,
        "table_id": f"detailed-{url_title}-table",
        "data": ordered.rows,
        "total": builder.total_row,
        "order": ordered.active,
        "order_name": f"{TABLE_ORDER_PREFIX}{url_title}",
        "columns": ORDER.columns,
    }


def _incomes(provider: DetailedDataProvider) -> tuple:
    return (_("Incomes"), "income", "", provider.get_incomes())


def _savings(provider: DetailedDataProvider) -> tuple:
    return (_("Savings"), "saving", "", provider.get_savings())


def _expense_type(title: str, type_slug: str, dto: DetailedDto) -> tuple:
    url = reverse("bookkeeping:detailed_type", kwargs={"type_slug": type_slug})
    return (title, type_slug, url, dto)


def _expense_types(type_slug: str, provider: DetailedDataProvider) -> list[tuple]:
    if not type_slug:
        return [
            _expense_type(title, slug, dto)
            for (title, slug), dto in provider.get_expenses().items()
        ]

    expense_type = provider.get_expense_type(type_slug)
    if not expense_type:
        return []

    dto = provider.get_expense(expense_type.slug)
    return [_expense_type(expense_type.title, expense_type.slug, dto)]


def _get_categories(
    category: str, type_slug: str, provider: DetailedDataProvider
) -> list[tuple[str, str, str, DetailedDto]]:
    match category:
        case "income":
            return [_incomes(provider)]

        case "saving":
            return [_savings(provider)]

        case "expenses":
            return _expense_types(type_slug, provider)

        case _:
            return []


def load_service(
    user: User,
    category: str,
    order: str = "",
    type_slug: str = "",
    orders: Mapping[str, str] = MappingProxyType({}),
) -> list[dict]:
    """The category's tables: a Type table at its own order of `orders`, any other, or
    one with none there, at `order`."""
    provider = DetailedDataProvider(user)
    contexts = []

    categories = _get_categories(category, type_slug, provider)

    for title, url_title, url, dto in categories:
        if context := build_context(
            title=title,
            url_title=url_title,
            dto=dto,
            year=provider.year,
            # a table with no url of its own is its whole Tab, sorted by `order`
            order=orders.get(url_title, order) if url else order,
            url=url,
        ):
            contexts.append(context)

    return sorted(contexts, key=lambda table: table["total"]["total_col"], reverse=True)
