import re

import pytest
from django.urls import reverse

from .factories import CountTypeFactory
from .urls import counter_url

pytestmark = pytest.mark.django_db


def _nothing_deleted(_yyy):
    pass


def _yyy_deleted(yyy):
    yyy.delete()


@pytest.mark.parametrize(
    "act, titles",
    [
        pytest.param(_nothing_deleted, ["XXX", "YYY"], id="every_counter"),
        pytest.param(_yyy_deleted, ["XXX"], id="only_the_counters_left"),
    ],
)
def test_menu_lists_the_counters(client_logged, act, titles):
    counters = {
        "XXX": CountTypeFactory(title="XXX"),
        "YYY": CountTypeFactory(title="YYY"),
    }

    act(counters["YYY"])
    content = client_logged.get(reverse("counts:empty"), follow=True).content.decode()

    # the empty page draws no Counter menu of its own: these are the navbar's
    assert re.findall(r'<a href="(/counts/\d+/)">([^<]*)</a>', content) == [
        (counter_url("counts:index", counters[title]), title) for title in titles
    ]
