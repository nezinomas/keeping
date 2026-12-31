from collections.abc import Callable
from itertools import chain
from typing import NamedTuple

import pytest
import time_machine
from django.db.models.signals import post_save
from django.urls import reverse
from factory.django import mute_signals

from ...accounts.models import AccountBalance
from ...accounts.tests.factories import AccountFactory
from ...bookkeeping.models import AccountWorth, PensionWorth, SavingWorth
from ...debts.models import Debt, DebtReturn
from ...debts.tests.factories import LendFactory
from ...expenses.models import Expense
from ...expenses.tests.factories import ExpenseNameFactory, ExpenseTypeFactory
from ...incomes.models import Income
from ...incomes.tests.factories import IncomeTypeFactory
from ...pensions.models import Pension, PensionBalance
from ...pensions.tests.factories import PensionTypeFactory
from ...plans.models import (
    DayPlan,
    ExpensePlan,
    IncomePlan,
    NecessaryPlan,
    SavingPlan,
)
from ...savings.models import Saving, SavingBalance
from ...savings.tests.factories import SavingTypeFactory
from ...transactions.models import SavingChange, SavingClose, Transaction
from ..lib.date import monthnames
from .utils import MONEY_TOO_LARGE, field_errors, field_value

pytestmark = pytest.mark.django_db

DAY = "1999-9-9"
LIMIT_CENTS = 1_000_000_000


class MoneyForm(NamedTuple):
    """One view that saves money: what a test posts beside its amounts, the amounts'
    names, and the columns they are stored in."""

    url: str
    model: type
    others: Callable
    amounts: tuple = ("price",)
    columns: tuple = ("price",)
    kwargs: dict = {}


WITH_FEE = {"amounts": ("price", "fee"), "columns": ("price", "fee")}


def _worth(url, model, field, owner):
    return MoneyForm(
        f"bookkeeping:{url}",
        model,
        lambda: {
            "form-TOTAL_FORMS": "1",
            "form-INITIAL_FORMS": "0",
            "form-0-date": DAY,
            f"form-0-{field}": owner().pk,
        },
        amounts=("form-0-price",),
    )


def _plan(url, model, others=dict):
    return MoneyForm(
        f"plans:{url}",
        model,
        lambda: {"year": "1999"} | others(),
        amounts=tuple(monthnames()),
    )


def _on_an_account(**others):
    return {"date": DAY, "account": AccountFactory().pk} | others


def _expense():
    name = ExpenseNameFactory()
    return _on_an_account(
        quantity="1", expense_type=name.parent.pk, expense_name=name.pk
    )


def _move(from_factory, to_factory):
    return lambda: {
        "date": DAY,
        "from_account": from_factory(title="From").pk,
        "to_account": to_factory(title="To").pk,
    }


MONEY_FORMS = {
    "expense": MoneyForm("expenses:new", Expense, _expense),
    "income": MoneyForm(
        "incomes:new",
        Income,
        lambda: _on_an_account(income_type=IncomeTypeFactory().pk),
    ),
    "debt": MoneyForm(
        "debts:new",
        Debt,
        lambda: _on_an_account(name="Petras"),
        kwargs={"debt_type": "lend"},
    ),
    "debt_return": MoneyForm(
        "debts:return_new",
        DebtReturn,
        lambda: _on_an_account(debt=LendFactory(date=DAY, price=LIMIT_CENTS).pk),
        kwargs={"debt_type": "lend"},
    ),
    "saving": MoneyForm(
        "savings:new",
        Saving,
        lambda: _on_an_account(saving_type=SavingTypeFactory().pk),
        **WITH_FEE,
    ),
    "pension": MoneyForm(
        "pensions:new",
        Pension,
        lambda: {"date": DAY, "pension_type": PensionTypeFactory().pk},
        **WITH_FEE,
    ),
    "transaction": MoneyForm(
        "transactions:new", Transaction, _move(AccountFactory, AccountFactory)
    ),
    "fund_sale": MoneyForm(
        "transactions:savings_close_new",
        SavingClose,
        _move(SavingTypeFactory, AccountFactory),
        **WITH_FEE,
    ),
    "fund_switch": MoneyForm(
        "transactions:savings_change_new",
        SavingChange,
        _move(SavingTypeFactory, SavingTypeFactory),
        **WITH_FEE,
    ),
    "account_worth": _worth(
        "accounts_worth_new", AccountWorth, "account", AccountFactory
    ),
    "saving_worth": _worth(
        "savings_worth_new", SavingWorth, "saving_type", SavingTypeFactory
    ),
    "pension_worth": _worth(
        "pensions_worth_new", PensionWorth, "pension_type", PensionTypeFactory
    ),
    "day_plan": _plan("day_new", DayPlan),
    "income_plan": _plan(
        "income_new", IncomePlan, lambda: {"income_type": IncomeTypeFactory().pk}
    ),
    "expense_plan": _plan(
        "expense_new", ExpensePlan, lambda: {"expense_type": ExpenseTypeFactory().pk}
    ),
    "saving_plan": _plan(
        "saving_new", SavingPlan, lambda: {"saving_type": SavingTypeFactory().pk}
    ),
    "necessary_plan": _plan(
        "necessary_new",
        NecessaryPlan,
        lambda: {"expense_type": ExpenseTypeFactory().pk, "title": "Rent"},
    ),
}

_each_form = pytest.mark.parametrize(
    "money", MONEY_FORMS.values(), ids=MONEY_FORMS.keys()
)


def _post(client, money, others, amount):
    return client.post(
        reverse(money.url, kwargs=money.kwargs),
        others | dict.fromkeys(money.amounts, amount),
    )


def _stored(model):
    return [
        list(table.objects.values())
        for table in (model, AccountBalance, SavingBalance, PensionBalance)
    ]


@_each_form
@time_machine.travel(DAY)
def test_an_amount_past_the_limit_is_refused_on_its_field(client_logged, money):
    others = money.others()
    before = _stored(money.model)

    response = _post(client_logged, money, others, "10000000,01")

    text = response.content.decode()
    assert field_errors(text) == [(name, MONEY_TOO_LARGE) for name in money.amounts]
    assert {field_value(text, name) for name in money.amounts} == {"10000000,01"}
    assert _stored(money.model) == before


def _edit_url(money, others):
    """The edit form's address: a plan's names its year and category."""
    kwargs = money.kwargs | {"pk": money.model.objects.latest("pk").pk}
    if money.url.startswith("plans:"):
        kwargs = {
            key if key in ("year", "title") else f"{key}_id": value
            for key, value in others.items()
        }

    return reverse(money.url.replace("new", "update"), kwargs=kwargs)


@pytest.mark.parametrize(
    "money",
    [
        pytest.param(money, id=name)
        for name, money in MONEY_FORMS.items()
        # a Worth has no edit form
        if not name.endswith("_worth")
    ],
)
@pytest.mark.parametrize(
    "typed, cents, shown",
    [
        pytest.param("1500,50", 150_050, "1500.50", id="tenths"),
        pytest.param("12", 1200, "12.00", id="whole"),
    ],
)
@time_machine.travel(DAY)
def test_an_untouched_edit_keeps_the_cents(
    client_logged, main_user, money, typed, cents, shown
):
    main_user.year = 1999
    main_user.save()
    others = money.others()
    _post(client_logged, money, others, typed)
    url = _edit_url(money, others)

    text = client_logged.get(url).content.decode()
    opened = {name: field_value(text, name) for name in money.amounts}
    saved = client_logged.post(url, others | opened, headers={"HX-Request": "true"})

    rows = money.model.objects.values_list(*money.columns)
    assert (opened, saved.status_code, list(chain(*rows))) == (
        dict.fromkeys(money.amounts, shown),
        204,
        [cents] * len(money.amounts),
    )


@_each_form
@time_machine.travel(DAY)
def test_an_amount_at_the_limit_is_stored(client_logged, money):
    # the seeds' balances are not read here, so their syncs would only cost time
    with mute_signals(post_save):
        others = money.others()

    _post(client_logged, money, others, "10000000")

    rows = money.model.objects.values_list(*money.columns)
    assert list(chain(*rows)) == [LIMIT_CENTS] * len(money.amounts)
