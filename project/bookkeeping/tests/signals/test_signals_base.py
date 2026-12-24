from types import SimpleNamespace

import pytest

from ...lib.balance_rows import AccountBalanceRows, SavingBalanceRows
from .strategies import owner


def sources(incomes, types):
    return SimpleNamespace(moves=[], incomes=incomes, expenses=[], have=[], types=types)


@pytest.mark.parametrize(
    "closes, years",
    [
        pytest.param(
            {1: 1999}, {1: [1999], 2: [1999, 2000, 2001]}, id="before_the_last"
        ),
        # the journal's last entry is in 2000; the open owner's years reach the close
        pytest.param(
            {1: 2003},
            {1: [*range(1999, 2004)], 2: [*range(1999, 2004)]},
            id="after_quiet_years",
        ),
        pytest.param(
            {1: 2003, 2: 2006},
            {1: [*range(1999, 2004)], 2: [*range(1999, 2007)]},
            id="two_after_quiet_years",
        ),
        pytest.param(
            {1: 20026},
            {1: [*range(1999, 2051)], 2: [*range(1999, 2051)]},
            id="a_mistyped_year",
        ),
    ],
)
@pytest.mark.parametrize("table", [AccountBalanceRows, SavingBalanceRows])
def test_table_years_end_past_the_last_entry_or_at_a_close(table, closes, years):
    incomes = [
        {"year": 1999, "incomes": 50, "category_id": 1},
        {"year": 1999, "incomes": 55, "category_id": 2},
        {"year": 2000, "incomes": 110, "category_id": 2},
    ]
    # an owner with no entry has no rows, and its close lays none
    closes = closes | {3: 2010}
    types = [owner(pk, closed=closes.get(pk)) for pk in (1, 2, 3)]
    actual = table(sources(incomes, types)).rows.collect()

    assert actual.select("category_id", "year").rows() == [
        (pk, year) for pk, laid in years.items() for year in laid
    ]


@pytest.mark.parametrize("table", [AccountBalanceRows, SavingBalanceRows])
def test_table_of_entries_without_owners_raises(table):
    incomes = [{"year": 1999, "incomes": 5, "fee": 1, "category_id": 1}]

    with pytest.raises(ValueError, match="owners"):
        table(sources(incomes, []))
