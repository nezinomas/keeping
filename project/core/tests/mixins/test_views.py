import re

import pytest
from django.urls import reverse

from ....accounts.tests.factories import AccountFactory
from ....savings.tests.factories import SavingTypeFactory
from ....users.views import Login
from ..utils import PICK

pytestmark = pytest.mark.django_db

OPTION = re.compile(r'<option value="(\d*)">([^<]*)</option>')
# the blank row each list opens with, so an empty list is still the dropdown
BLANK = ("", PICK)


@pytest.mark.usefixtures("quiet_syncs")
@pytest.mark.parametrize(
    "url_name, factory",
    [
        pytest.param("transactions:load_saving_type", SavingTypeFactory, id="fund"),
        pytest.param("accounts:load", AccountFactory, id="account"),
    ],
)
@pytest.mark.parametrize(
    "data_of, listed",
    [
        pytest.param(
            lambda source: {"from_account": source.pk},
            lambda other: [BLANK, (str(other.pk), "Other")],
            id="source",
        ),
        pytest.param(lambda source: {}, lambda other: [BLANK], id="no-value"),
        pytest.param(
            lambda source: {"from_account": "x"},
            lambda other: [BLANK],
            id="not-a-number",
        ),
    ],
)
def test_a_load_view_lists_the_journals_open_items_but_the_source(
    client_logged, second_user, url_name, factory, data_of, listed
):
    source = factory(title="Source")
    other = factory(title="Other")
    factory(title="Closed", closed=1000)
    factory(title="Foreign", journal=second_user.journal)

    actual = client_logged.get(reverse(url_name), data_of(source)).content.decode()

    assert OPTION.findall(actual) == listed(other)


@pytest.mark.parametrize(
    "url_name",
    [
        pytest.param("transactions:load_saving_type", id="fund"),
        pytest.param("accounts:load", id="account"),
        pytest.param("accounts:new", id="account_new"),
    ],
)
def test_a_view_sends_the_anonymous_to_login(client, url_name):
    response = client.get(reverse(url_name), follow=True)

    assert response.resolver_match.func.view_class is Login
