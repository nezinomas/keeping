from datetime import date

import pytest

from ....accounts.tests.factories import AccountFactory
from ....core.tests.utils import INVALID_CHOICE
from ... import forms
from .. import factories
from ..helpers import DEBT_FACTORIES, DEBT_TYPES, RETURN_FACTORIES

TODAY = date(2000, 2, 2)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("quiet_syncs")]


def test_debt_return_init_fields(main_user):
    form = forms.DebtReturnForm(user=main_user, today=TODAY, debt_type="lend").as_p()

    assert '<input type="text" name="date"' in form
    assert '<select name="account"' in form
    assert '<select name="debt"' in form
    assert '<input type="text" name="price"' in form
    assert '<textarea name="remark"' in form


@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_return_only_not_closed(main_user, debt_type):
    # both named: the assertions match substrings, and Faker can draw "Tim" inside
    # "Timothy" — a pass or fail that says nothing about what the form excluded
    closed = DEBT_FACTORIES[debt_type](name="Closed debt", closed=True)
    not_closed = DEBT_FACTORIES[debt_type](name="Open debt", closed=False)

    form = forms.DebtReturnForm(user=main_user, today=TODAY, debt_type=debt_type).as_p()

    assert closed.name not in form
    assert not_closed.name in form


@pytest.mark.parametrize("debt_type", DEBT_TYPES)
@pytest.mark.parametrize(
    "price, errors",
    [
        pytest.param(
            "60.01", {"price": ["Mokėtina suma viršija skolą."]}, id="cent_over"
        ),
        pytest.param("60", {}, id="all_that_is_left"),
    ],
)
@pytest.mark.parametrize(
    "editing",
    [
        pytest.param(lambda save_return: None, id="new"),
        # a saved return of 30 edited: only the other returns count against the debt
        pytest.param(lambda save_return: save_return(price=3000), id="edited"),
    ],
)
def test_debt_return_price_higher(main_user, debt_type, price, errors, editing):
    a = AccountFactory()
    b = DEBT_FACTORIES[debt_type](price=10000)
    RETURN_FACTORIES[debt_type](debt=b, price=4000)
    edited = editing(lambda **kwargs: RETURN_FACTORIES[debt_type](debt=b, **kwargs))

    form = forms.DebtReturnForm(
        user=main_user,
        today=TODAY,
        debt_type=debt_type,
        instance=edited,
        data={
            "date": "1999-1-1",
            "debt": b.pk,
            "price": price,
            "account": a.pk,
        },
    )

    assert form.errors == errors


@pytest.mark.parametrize(
    "day, errors",
    [
        pytest.param(
            "2000-12-31", {"date": ["Data yra ankstesnė nei skolos data."]}, id="before"
        ),
        pytest.param("2001-01-01", {}, id="the_debts_own_day"),
    ],
)
def test_debt_return_date_earlier(main_user, day, errors):
    a = AccountFactory()
    b = factories.LendFactory(date=date(2001, 1, 1))

    form = forms.DebtReturnForm(
        user=main_user,
        today=TODAY,
        debt_type="lend",
        data={
            "date": day,
            "debt": b.pk,
            "price": "1",
            "account": a.pk,
        },
    )

    assert form.errors == errors


@pytest.mark.parametrize("field", ["account", "debt"])
def test_debt_return_rejects_an_account_or_debt_of_another_journal(
    main_user, second_user, field
):
    data = {
        "date": "1999-12-02",
        "price": 0.01,
        "account": AccountFactory(title="Mine", journal=main_user.journal).pk,
        "debt": factories.LendFactory(journal=main_user.journal, price=200000).pk,
    }
    foreign = {
        "account": AccountFactory(title="Theirs", journal=second_user.journal),
        "debt": factories.LendFactory(journal=second_user.journal, price=200000),
    }
    data[field] = foreign[field].pk

    form = forms.DebtReturnForm(
        user=main_user, today=TODAY, debt_type="lend", data=data
    )

    assert not form.is_valid()
    assert form.errors == {field: [INVALID_CHOICE]}
