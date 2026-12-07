import re

from django.db import connection
from django.test.utils import CaptureQueriesContext

from ...core.tests.utils import (
    ROW,
    ROW_ACT,
    flat_figure_cells,
    hook,
    hooks_of,
    lead_text,
)
from ..models import Debt
from .factories import (
    BorrowFactory,
    BorrowReturnFactory,
    LendFactory,
    LendReturnFactory,
)

LEND, BORROW = Debt.DebtType.LEND, Debt.DebtType.BORROW
DEBT_TYPES = [LEND, BORROW]

DEBT_FACTORIES = {Debt.DebtType.LEND: LendFactory, Debt.DebtType.BORROW: BorrowFactory}
RETURN_FACTORIES = {
    Debt.DebtType.LEND: LendReturnFactory,
    Debt.DebtType.BORROW: BorrowReturnFactory,
}

TAB_PATHS = {Debt.DebtType.LEND: "/debts/", Debt.DebtType.BORROW: "/debts/borrow/"}
RETURN_TAB_PATHS = {
    Debt.DebtType.LEND: "/debts/returns/",
    Debt.DebtType.BORROW: "/debts/borrow/returns/",
}

CELL = re.compile(r'<td class="([^"]*)" data-cell="([^"]*)">([^<]*)</td>')
FIGURE = ("main__figure",)
FOLDED_FIGURE = ("main__figure", "main__fold")
# the Other party's name, and the Closed label beside it or ""
NAME_AND_LABEL = re.compile(
    rf"<td {hook('main__name')}>([^<]*?)"
    rf"(?: <span {hook('main__closed')}>([^<]*)</span>)?</td>"
)


# a row's first cell, up to its end: a Lead cell holds no other cell
FIRST_CELL = re.compile(r"\s*<td\b(?:(?!</td>)[\s\S])*</td>")
# the date in a Lead cell, its edit link's text
LEAD_DATE = re.compile(lead_text("main__date"))


def first_cell(cells):
    """The first cell of a row's `cells`."""
    return FIRST_CELL.match(cells)[0]


def lead_dates(content):
    """The date each row's first cell draws as its Lead cell's edit link."""
    return [
        found
        for _url, cells in ROW.findall(content)
        for found in LEAD_DATE.findall(first_cell(cells))
    ]


def lead_cell_acts(content):
    """(the url a row's double click opens, [(url, label) of each act in its first
    cell]) of each row: core's `row_acts` anchored to the first cell, read beside it."""
    return [
        (url, ROW_ACT.findall(first_cell(cells))) for url, cells in ROW.findall(content)
    ]


def names(content):
    """The Other party's name of each row, without its Closed label."""
    return [name for name, _ in NAME_AND_LABEL.findall(content)]


def figure_cells(content):
    """(hooks, data-cell, text) of each money cell, its hooks those it folds by."""
    return [
        (hooks_of(classes, *FOLDED_FIGURE), state, text)
        for classes, state, text in CELL.findall(flat_figure_cells(content))
        if "main__figure" in classes.split()
    ]


def assert_balance(actual, *, title, incomes, expenses, balance):
    assert actual.account.title == title
    assert actual.incomes == incomes
    assert actual.expenses == expenses
    assert actual.balance == balance


def account_read_queries(service):
    with CaptureQueriesContext(connection) as captured:
        for row in service.objects:
            row.account.title
    return len(captured)
