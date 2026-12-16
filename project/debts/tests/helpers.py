import re

from django.db import connection
from django.test.utils import CaptureQueriesContext

from ...core.tests.utils import (
    ROW,
    first_cell,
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
# the refusal to close a debt not yet returned, as its msgstr spells it
CANT_CLOSE = "Negalite uždaryti dar negrąžintos skolos."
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


# the date in a Lead cell, its edit link's text
LEAD_DATE = re.compile(lead_text("main__date"))


def lead_dates(content):
    """The date each row's first cell draws as its Lead cell's edit link."""
    return [
        found
        for _url, cells in ROW.findall(content)
        for found in LEAD_DATE.findall(first_cell(cells))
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


def balance_fields(row):
    return {
        "title": row.account.title,
        "incomes": row.incomes,
        "expenses": row.expenses,
        "balance": row.balance,
    }


def assert_balance(actual, *, title, incomes, expenses, balance):
    assert balance_fields(actual) == {
        "title": title,
        "incomes": incomes,
        "expenses": expenses,
        "balance": balance,
    }


def account_read_queries(service):
    with CaptureQueriesContext(connection) as captured:
        for row in service.objects:
            row.account.title
    return len(captured)
