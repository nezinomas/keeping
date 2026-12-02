from ...lib.filter_line import month_items
from ..utils import MONTH_NAMES


def test_month_items_name_each_month_link_it_and_mark_the_active():
    actual = month_items(lambda month: f"/m/{month}/", {3})

    assert [(item.label, item.url, item.active) for item in actual] == [
        (label, f"/m/{month}/", month == 3)
        for month, label in enumerate(MONTH_NAMES, start=1)
    ]
