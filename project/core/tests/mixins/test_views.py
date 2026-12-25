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
    "query_of, listed",
    [
        pytest.param(
            lambda pks: {"from_account": pks["Source"]}, ["Other"], id="source"
        ),
        pytest.param(
            lambda pks: {"from_account": pks["Source"], "year": "1998"},
            ["Closed", "Other"],
            id="its_rows_year",
        ),
        *[
            pytest.param(
                lambda pks, year=year: {"from_account": pks["Source"], "year": year},
                ["Other"],
                id=name,
            )
            for name, year in {"year_not_a_number": "x", "year_0": "0"}.items()
        ],
        pytest.param(
            lambda pks: {"from_account": pks["Foreign"], "year": "1998"},
            ["Closed", "Other", "Source"],
            id="another_journals_source",
        ),
        pytest.param(lambda pks: {}, [], id="no-value"),
        pytest.param(lambda pks: {"from_account": "x"}, [], id="not-a-number"),
    ],
)
def test_a_load_view_lists_the_journals_open_items_but_the_source(
    main_user, client_logged, second_user, url_name, factory, query_of, listed
):
    main_user.year = 1999
    main_user.save()
    pks = {
        "Source": factory(title="Source").pk,
        "Other": factory(title="Other").pk,
        "Closed": factory(title="Closed", closed=1998).pk,
        "Foreign": factory(title="Foreign", journal=second_user.journal).pk,
    }

    actual = client_logged.get(reverse(url_name), query_of(pks)).content.decode()

    expected = [BLANK, *[(str(pks[title]), title) for title in listed]]
    assert OPTION.findall(actual) == expected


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
