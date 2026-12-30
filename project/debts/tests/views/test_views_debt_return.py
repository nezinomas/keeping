import re
from datetime import date

import pytest
from django.urls import reverse

from ....accounts.tests.factories import AccountFactory
from ....core.tests.utils import (
    ROW_ACT,
    ROW_BUTTON,
    divider,
    first_cell,
    hook,
    row_widths,
)
from ... import models
from ..helpers import (
    BORROW,
    DEBT_FACTORIES,
    DEBT_TYPES,
    LEAD_DATE,
    RETURN_FACTORIES,
    RETURN_TAB_PATHS,
    names,
)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("quiet_syncs")]


@pytest.mark.parametrize(
    "others, price, saved, returned",
    [
        pytest.param((), "1", 1_00, 1_00, id="alone"),
        pytest.param((40_00, 50_00), "6", 6_00, 96_00, id="with_returns"),
    ],
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_return_update(client_logged, debt_type, others, price, saved, returned):
    debt = DEBT_FACTORIES[debt_type](date=date(1999, 1, 1), price=100_00)
    for other in others:
        RETURN_FACTORIES[debt_type](debt=debt, price=other)
    # on another Debt and day than the posted ones: both have a change to make
    left = DEBT_FACTORIES[debt_type](price=100_00)
    # with_returns: counted on the posted Debt, it would leave too little for 6
    RETURN_FACTORIES[debt_type](debt=left, price=50_00)
    e = RETURN_FACTORIES[debt_type](debt=left, date=date(1999, 1, 2), price=5_00)
    a = AccountFactory(title="AAA")

    data = {
        "date": "1999-1-5",
        "price": price,
        "remark": "Pastaba",
        "account": a.pk,
        "debt": debt.pk,
    }
    url = reverse("debts:return_update", kwargs={"pk": e.pk, "debt_type": debt_type})
    client_logged.post(url, data)

    actual = models.DebtReturn.objects.get(pk=e.pk)
    assert actual.debt == debt
    assert actual.date == date(1999, 1, 5)
    assert actual.price == saved
    assert actual.account.title == "AAA"
    assert actual.remark == "Pastaba"
    assert models.Debt.objects.get(pk=debt.pk).returned == returned


RETURN_ROW = re.compile(
    r'<tr(?: hx-get="([^"]+)" hx-trigger="([^"]*)" hx-target="([^"]*)"'
    r' hx-sync="this:drop")? '
    r'class="([^"]*)">(.*?)</tr>',
    re.DOTALL,
)


@pytest.mark.parametrize(
    "debts, divided",
    [
        pytest.param(
            [("A", False, [2, 2]), ("B", False, [2])],
            [("", "A"), ("", "A"), ("table-group-divider", "B")],
            id="name",
        ),
        pytest.param(
            [("A", False, [2]), ("A", True, [2])],
            [("", "A"), ("table-group-divider", "A")],
            id="closed",
        ),
        # one name, one date: the Returns' days interleave unless the Debt orders them
        pytest.param(
            [("A", True, [4, 2]), ("A", True, [3])],
            [("", "A"), ("", "A"), ("table-group-divider", "A")],
            id="two_closed_of_one_name",
        ),
    ],
)
def test_a_return_tab_divides_its_debts(client_logged, debts, divided):
    for name, closed, days in debts:
        debt = DEBT_FACTORIES[BORROW](name=name, closed=closed)
        for day in days:
            RETURN_FACTORIES[BORROW](debt=debt, date=date(1999, 1, day))

    content = client_logged.get(RETURN_TAB_PATHS[BORROW]).content.decode("utf-8")
    rows = RETURN_ROW.findall(content)

    assert [
        (divider(classes), "".join(names(cells))) for *_, classes, cells in rows
    ] == divided


# a Closed Debt's Return's date, a plain cell; an open one's, its Lead cell
DATE_CELL = re.compile(rf"<td {hook('main__date')}>([^<]*)</td>")
BIN_CELL = re.compile(rf"<td {hook('bin-cell')}>([\s\S]*?)</td>")


def test_a_return_tab_orders_by_debt_then_its_latest_return(client_logged):
    # each Debt's (date, name, creation) and each Return's day apart from every key's
    # reverse, so dropping or flipping any one key reorders the rows
    debts = [
        ("Late", date(1999, 3, 1), [5]),
        ("B", date(1999, 1, 1), [2, 4]),
        ("B", date(1999, 1, 1), [3]),
        ("A", date(1999, 1, 1), [5]),
    ]
    for name, day, return_days in debts:
        debt = DEBT_FACTORIES[BORROW](name=name, date=day, closed=True)
        for return_day in return_days:
            RETURN_FACTORIES[BORROW](debt=debt, date=date(1999, day.month, return_day))

    content = client_logged.get(RETURN_TAB_PATHS[BORROW]).content.decode("utf-8")
    rows = RETURN_ROW.findall(content)

    assert [
        ("".join(names(cells)), "".join(DATE_CELL.findall(cells))) for *_, cells in rows
    ] == [
        ("Late", "1999-03-05"),
        ("A", "1999-01-05"),
        ("B", "1999-01-04"),
        ("B", "1999-01-02"),
        ("B", "1999-01-03"),
    ]


@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_a_closed_debts_return_row_opens_nothing(client_logged, debt_type):
    # the open row first: a Closed row must not keep the url the row above drew
    open_return = RETURN_FACTORIES[debt_type](debt__name="Open")
    closed = DEBT_FACTORIES[debt_type](name="Shut", closed=True)
    closed_return = RETURN_FACTORIES[debt_type](debt=closed)

    content = client_logged.get(RETURN_TAB_PATHS[debt_type]).content.decode("utf-8")
    rows = [
        (
            get,
            ROW_ACT.findall(cells) + ROW_BUTTON.findall(cells),
            # the same acts, each read from its own cell alone
            ROW_ACT.findall(first_cell(cells)),
            [ROW_ACT.findall(content) for content in BIN_CELL.findall(cells)],
            LEAD_DATE.findall(first_cell(cells)),
            DATE_CELL.findall(cells),
        )
        for get, _trigger, _target, _divider, cells in RETURN_ROW.findall(content)
    ]

    kwargs = {"pk": open_return.pk, "debt_type": debt_type}
    update = reverse("debts:return_update", kwargs=kwargs)
    edit = (update, "Redaguoti")
    delete = (reverse("debts:return_delete", kwargs=kwargs), "Trinti")
    assert (rows, row_widths(content)) == (
        [
            (
                update,
                [edit, delete],
                [edit],
                [[delete]],
                [f"{open_return.date:%Y-%m-%d}"],
                [],
            ),
            # a Closed Debt's Return: its date a plain cell, no link, its Bin cell empty
            ("", [], [], [[]], [], [f"{closed_return.date:%Y-%m-%d}"]),
        ],
        # both rows as wide as the head
        [[6]],
    )
