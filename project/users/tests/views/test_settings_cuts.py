"""Settings' *Nebūtinos išlaidos*: what each type costs a month and how long the money
lasts, for ticks not yet saved."""

import json
import re
from datetime import date

import pytest
import time_machine
from django.urls import reverse

from ....bookkeeping.tests.helper import quiet_build, row_cells
from ....bookkeeping.tests.signals.helpers import buy, worth
from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import count_queries, hook, tab_fragment
from ....expenses.models import ExpenseType
from ....expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ....incomes.tests.factories import IncomeFactory
from ....journals.models import Journal
from ....journals.tests.factories import JournalFactory
from ....savings.tests.factories import SavingTypeFactory
from ..factories import UserFactory

pytestmark = pytest.mark.django_db

SETTINGS = "/settings/journal/"
MONTHS = "/settings/journal/months/"
# the six whole months before it: January to June
TODAY = "1999-07-15"
UNCHANGED = "Nekeičiant išlaidų"
AFTER_CUTS = "Sumažinus išlaidas"
GIVEN_UP = "Atsisakoma per mėnesį"


@pytest.fixture(autouse=True)
def _on_the_day():
    with time_machine.travel(TODAY):
        yield


def _their_journal():
    journal = JournalFactory(title="Theirs")
    UserFactory(username="ana", email="ana@ana.lt", journal=journal)
    return journal


def _spend(title, price, when=date(1999, 5, 1), **owner):
    kind = ExpenseTypeFactory(title=title, **owner)
    _spend_on(kind, price, when)
    return kind


def _spend_on(kind, price, when):
    name = ExpenseNameFactory(title=f"{kind.title} vardas", parent=kind)
    ExpenseFactory(expense_type=kind, expense_name=name, price=price, date=when)


@pytest.fixture(name="money")
def fixture_money(main_user):
    """The hand-worked example: 6.000 € in accounts, 3.000 € in funds, 3.000 € in
    pension funds; in the six months 4.800 € on Maistas, 1.200 € on Kelionės, 1.800 €
    of Savings. Its types by title."""
    main_user.year = 1999
    main_user.save()
    with quiet_build(main_user):
        # 6.000 left, 6.000 spent, 1.800 saved, 1.000 bought the year before
        IncomeFactory(price=14_800_00, date=date(1998, 1, 1))
        food = _spend("Maistas", 4_800_00)
        trips = _spend("Kelionės", 1_200_00)
        funds = SavingTypeFactory(title="Akcijos", type="funds")
        buy(funds, 1_800_00, when=date(1999, 2, 1))
        worth(funds, 3_000_00, year=1999)
        pensions = SavingTypeFactory(title="Pensija", type="pensions")
        buy(pensions, 1_000_00, when=date(1998, 2, 1))
        worth(pensions, 3_000_00, year=1999)
    return {"Maistas": food, "Kelionės": trips}


def _figures(content):
    """(title, figures) of each row of the months."""
    return [
        (title, [figure.strip() for figure in re.findall(r"<td[^>]*>([^<]*)<", row)])
        for title, row in re.findall(
            r'<tr[^>]*>\s*<th scope="row">([^<]*)</th>(.*?)</tr>', content, re.S
        )
    ]


def _ticked(client, kinds, *, savings=False):
    """The months' answer to `kinds` ticked."""
    data = {"choices": [getattr(kind, "pk", kind) for kind in kinds]}
    if savings:
        data["savings"] = "on"
    return client.get(MONTHS, data, headers={"HX-Request": "true"}).content.decode()


@pytest.mark.parametrize(
    "ticked, savings, rows",
    [
        pytest.param(
            [],
            False,
            [
                (UNCHANGED, ["9,0", "12,0"]),
                (AFTER_CUTS, ["9,0", "12,0"]),
                (GIVEN_UP, [NOTHING]),
            ],
            id="nothing",
        ),
        pytest.param(
            ["Kelionės"],
            False,
            [
                (UNCHANGED, ["9,0", "12,0"]),
                (AFTER_CUTS, ["11,3", "15,0"]),
                (GIVEN_UP, ["200"]),
            ],
            id="a_type",
        ),
        pytest.param(
            ["Kelionės"],
            True,
            [
                (UNCHANGED, ["6,9", "9,2"]),
                (AFTER_CUTS, ["11,3", "15,0"]),
                (GIVEN_UP, ["500"]),
            ],
            id="a_type_and_savings",
        ),
        pytest.param(
            ["Kelionės", "Maistas"],
            False,
            [
                (UNCHANGED, ["9,0", "12,0"]),
                (AFTER_CUTS, ["", ""]),
                (GIVEN_UP, ["1.000"]),
            ],
            id="no_spending_left",
        ),
    ],
)
def test_the_months_follow_ticks_that_are_not_saved(
    client_logged, money, ticked, savings, rows
):
    before = Journal.objects.values().get(pk=money["Maistas"].journal.pk)

    content = _ticked(
        client_logged, [money[title] for title in ticked], savings=savings
    )

    assert _figures(content) == rows
    assert Journal.objects.values().get(pk=before["id"]) == before


def test_no_spending_at_all_draws_blank_months(client_logged):
    assert _figures(_ticked(client_logged, [])) == [
        (UNCHANGED, ["", ""]),
        (AFTER_CUTS, ["", ""]),
        (GIVEN_UP, [NOTHING]),
    ]


def test_the_months_count_no_tick_but_the_journals_own_types(client_logged, money):
    # titled as this journal's own: only its key keeps it out. The factory would hand
    # back that own type
    theirs = ExpenseType.objects.create(title="Maistas", journal=_their_journal())
    keys = [theirs, "abc", "", "9" * 30, "-1", money["Kelionės"]]

    content = _ticked(client_logged, keys)

    assert _figures(content)[1:] == [
        (AFTER_CUTS, ["11,3", "15,0"]),
        (GIVEN_UP, ["200"]),
    ]


# (label, figure) of each type's row, Taupymas' the last
COST = re.compile(
    rf"<label {hook('form-label')}[^>]*>\s*([^<]*?)\s*</label>"
    rf"(?:\s*</div>)*\s*<span {hook('cuts__sum')}[^>]*>([^<]*)</span>"
)


def test_each_type_and_savings_show_their_monthly_cost(main_user, client_logged, money):
    with quiet_build(main_user):
        # outside the six months: the running one, and the last of the year before
        _spend_on(money["Kelionės"], 700_00, date(1999, 7, 1))
        _spend_on(money["Kelionės"], 700_00, date(1998, 12, 31))
        _spend("Kava", 1)
        ExpenseTypeFactory(title="Sportas")
        _spend("Svetimos", 900_00, journal=_their_journal())

    content = tab_fragment(client_logged, SETTINGS)

    assert COST.findall(content) == [
        ("Kava", "0"),
        ("Kelionės", "200"),
        ("Maistas", "800"),
        ("Sportas", NOTHING),
        ("Taupymas", "300"),
    ]


def test_no_spending_at_all_costs_nothing(client_logged):
    ExpenseTypeFactory(title="Sportas")

    content = tab_fragment(client_logged, SETTINGS)

    assert COST.findall(content) == [("Sportas", NOTHING), ("Taupymas", NOTHING)]


def _start_page_rows(client):
    """*Be pajamų*'s months, and the sum its cuts save."""
    content = tab_fragment(client, reverse("bookkeeping:tab_overview"))
    saved = re.search(
        rf"<th>Nebūtinos išlaidos <span {hook('main__figure--muted')}>([^<]*)<", content
    )
    return [
        (UNCHANGED, row_cells(content, f"{UNCHANGED}, mėn")),
        (AFTER_CUTS, row_cells(content, f"{AFTER_CUTS}, mėn")),
        (GIVEN_UP, [saved[1]]),
    ]


# 1998: 13.800 € in accounts, no worth yet
@pytest.mark.parametrize(
    "year, savings, unchanged",
    [
        pytest.param(1999, False, ["9,0", "12,0"], id="1999"),
        pytest.param(1999, True, ["6,9", "9,2"], id="1999_savings"),
        pytest.param(1998, False, ["13,8", "13,8"], id="1998"),
    ],
)
def test_the_settings_open_with_the_start_pages_months(
    main_user, client_logged, money, year, savings, unchanged
):
    main_user.year = year
    main_user.save()
    journal = main_user.journal
    journal.unnecessary_savings = savings
    journal.unnecessary_expenses = json.dumps([money["Kelionės"].pk])
    journal.save()

    rows = _figures(tab_fragment(client_logged, SETTINGS))

    assert rows == _start_page_rows(client_logged)
    assert rows[0] == (UNCHANGED, unchanged)


@pytest.mark.parametrize("savings", [False, True])
def test_a_save_gives_the_start_page_the_months_the_ticks_showed(
    client_logged, money, savings
):
    ticks = {"choices": [money["Kelionės"].pk]} | ({"savings": "on"} if savings else {})
    shown = _figures(_ticked(client_logged, [money["Kelionės"]], savings=savings))
    untouched = _start_page_rows(client_logged)

    client_logged.post(SETTINGS, {"lang": "lt", "title": "Mine"} | ticks)

    assert shown == _start_page_rows(client_logged) != untouched


def test_a_refused_save_draws_the_months_of_its_ticks(client_logged, money):
    ticks = {"choices": [money["Kelionės"].pk, "abc"], "savings": "on"}

    content = client_logged.post(
        SETTINGS,
        {"lang": "lt", "title": "xx"} | ticks,
        headers={"HX-Request": "true"},
    ).content.decode()

    assert _figures(content) == [
        (UNCHANGED, ["6,9", "9,2"]),
        (AFTER_CUTS, ["11,3", "15,0"]),
        (GIVEN_UP, ["500"]),
    ]


@pytest.mark.parametrize("table", ["expenses_expense", "savings_saving"])
def test_the_settings_read_the_six_months_once(main_user, client_logged, table):
    Journal.objects.filter(pk=main_user.journal.pk).update(unnecessary_savings=True)

    reads = count_queries(
        lambda: client_logged.get(SETTINGS), containing=f'FROM "{table}"'
    )

    assert reads == 1


def test_the_settings_queries_do_not_grow_with_the_types(main_user, client_logged):
    def queries_with(titles):
        with quiet_build(main_user):
            for title in titles:
                _spend(title, 6_00)
                buy(SavingTypeFactory(title=title), 6_00, when=date(1999, 2, 1))
        pks = [*ExpenseType.objects.values_list("pk", flat=True)]
        Journal.objects.update(unnecessary_expenses=json.dumps(pks))
        return count_queries(lambda: client_logged.get(SETTINGS))

    two = queries_with(["AAA", "BBB"])

    assert queries_with(["CCC", "DDD", "EEE", "FFF"]) == two
