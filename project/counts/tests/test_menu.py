import re

import pytest
from django.urls import reverse

from .factories import CountTypeFactory

pytestmark = pytest.mark.django_db


def _link(obj):
    url = reverse("counts:index", kwargs={"pk": obj.pk})
    return f'href="{url}">{obj.title}</a>'


def test_menu_lists_every_counter(client_logged):
    obj1 = CountTypeFactory(title="XXX")
    obj2 = CountTypeFactory(title="YYY")

    content = client_logged.get(reverse("counts:empty"), follow=True).content.decode()

    assert _link(obj1) in content
    assert _link(obj2) in content


def test_menu_lists_only_the_counters_left(client_logged):
    obj1 = CountTypeFactory(title="XXX")
    obj2 = CountTypeFactory(title="YYY")
    gone = reverse("counts:index", kwargs={"pk": obj2.pk})

    obj2.delete()
    content = client_logged.get(reverse("counts:empty"), follow=True).content.decode()

    assert f'href="{gone}"' not in content
    # the empty page draws no Counter menu of its own: these are the navbar's
    assert re.findall(r'<a href="(/counts/\d+/)">([^<]*)</a>', content) == [
        (reverse("counts:index", kwargs={"pk": obj1.pk}), "XXX")
    ]
