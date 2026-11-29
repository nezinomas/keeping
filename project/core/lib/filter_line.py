from collections.abc import Callable, Container
from dataclasses import dataclass

from .translation import month_names


@dataclass(frozen=True)
class FilterItem:
    label: str
    url: str
    active: bool


def month_items(
    url_of: Callable[[int], str], active: Container[int]
) -> list[FilterItem]:
    return [
        FilterItem(label, url_of(month), month in active)
        for month, label in enumerate(month_names().values(), start=1)
    ]
