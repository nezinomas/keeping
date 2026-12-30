import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ....core.lib.stat_card import EMPTY, HIGH, NEUTRAL
from ....core.tests.utils import drawn_euros
from ...lib.calc_day_sum import DataDto, PlanCalculateDaySum
from ...services.cards import DayCards, ExpenseCards, IncomeCards, SavingCards

ZERO_MONTHS = [0] * 12
MONTH_LEN = [{"month": m, "amount": 30} for m in range(1, 13)]
INCOMES_FOR_25_PER_DAY = [75_000] * 12


def _months(amounts):
    return [{"month": i + 1, "amount": amount} for i, amount in enumerate(amounts)]


def _data(
    incomes=ZERO_MONTHS,
    savings=ZERO_MONTHS,
    expenses_regular=ZERO_MONTHS,
    expenses_necessary=ZERO_MONTHS,
    necessary=ZERO_MONTHS,
    per_day=(),
):
    return DataDto(
        incomes=_months(incomes),
        expenses_regular=_months(expenses_regular),
        expenses_necessary=_months(expenses_necessary),
        savings=_months(savings),
        per_day=_months(per_day),
        necessary=_months(necessary),
        month_len=MONTH_LEN,
    )


def _card(cards, title):
    return {card.title: card for card in cards}[title]


def _day_cards(data):
    return DayCards.build(PlanCalculateDaySum(data), 6)


@pytest.mark.parametrize(
    "build, data, empty",
    [
        pytest.param(
            IncomeCards.build,
            _data(),
            ["Per metus", "Mėnesio mediana"],
            id="incomes",
        ),
        pytest.param(
            SavingCards.build,
            _data(incomes=[1_200_000] * 12),
            ["Per metus", "Planuotų pajamų dalis", "Per mėnesį"],
            id="savings-with-incomes",
        ),
        pytest.param(
            ExpenseCards.build,
            _data(savings=[300_000] + [0] * 11),
            ["Per metus", "Būtinos", "Kasdienės", "Per mėnesį"],
            id="expenses-with-savings",
        ),
        pytest.param(
            ExpenseCards.build,
            _data(expenses_regular=[1000] * 12),
            ["Būtinos"],
            id="necessary",
        ),
        pytest.param(
            ExpenseCards.build,
            _data(expenses_necessary=[500] * 12, necessary=[200] * 12),
            ["Kasdienės"],
            id="everyday",
        ),
        pytest.param(
            SavingCards.build,
            _data(savings=[300_000] + [0] * 11),
            ["Planuotų pajamų dalis"],
            id="share-without-incomes",
        ),
        pytest.param(
            _day_cards,
            _data(incomes=INCOMES_FOR_25_PER_DAY, per_day=ZERO_MONTHS),
            ["Dienos planas šį mėnesį"],
            id="day-plan",
        ),
        pytest.param(
            _day_cards,
            _data(per_day=[3000] * 12),
            ["Suma dienai šį mėnesį"],
            id="sum-per-day-without-incomes",
        ),
    ],
)
def test_cards_are_empty_without_their_plans(build, data, empty):
    cards = build(data)

    assert [card.title for card in cards if card.state == EMPTY] == empty


MIXED_EXPENSES = _data(
    expenses_regular=[1000] * 12,
    expenses_necessary=[500] * 12,
    necessary=[200] * 12,
    savings=[100] * 12,
)


@pytest.mark.parametrize(
    "build, data, title, drawn",
    [
        pytest.param(
            SavingCards.build,
            _data(incomes=[1_200_000] * 12, savings=[1_000_000] + [0] * 11),
            "Per mėnesį",
            ("833", ""),
            id="per-month-savings",
        ),
        pytest.param(
            ExpenseCards.build,
            _data(expenses_regular=[1_000_000] + [0] * 11),
            "Per mėnesį",
            ("833", ""),
            id="per-month-expenses",
        ),
        pytest.param(
            IncomeCards.build,
            _data(incomes=[1000] * 12),
            "Per metus",
            ("120", ""),
            id="per-year-incomes",
        ),
        pytest.param(
            SavingCards.build,
            _data(incomes=[100_000] * 12, savings=[25_000] * 12),
            "Per metus",
            ("3.000", ""),
            id="per-year-savings",
        ),
        # the mean is 9250 cents, the median 1000
        pytest.param(
            IncomeCards.build,
            _data(incomes=[1000] * 11 + [100_000]),
            "Mėnesio mediana",
            ("10", ""),
            id="median-not-the-mean",
        ),
        pytest.param(
            IncomeCards.build,
            _data(incomes=[100_000] + [0] * 11),
            "Mėnesio mediana",
            ("0", ""),
            id="median-zero",
        ),
        pytest.param(
            SavingCards.build,
            _data(incomes=[1_200_000] + [0] * 11, savings=[300_000] + [0] * 11),
            "Planuotų pajamų dalis",
            ("25", "%"),
            id="share-of-planned-incomes",
        ),
        # 75 %: a 1 % slip in the formula moves it past a rounding (75,75 or 74,25)
        pytest.param(
            SavingCards.build,
            _data(incomes=[1_200_000] + [0] * 11, savings=[900_000] + [0] * 11),
            "Planuotų pajamų dalis",
            ("75", "%"),
            id="share-of-planned-incomes-three-quarters",
        ),
        # 102,5 %, a float hair under its half when divided first
        pytest.param(
            SavingCards.build,
            _data(incomes=[1560] + [0] * 11, savings=[1599] + [0] * 11),
            "Planuotų pajamų dalis",
            ("103", "%"),
            id="share-of-planned-incomes-at-a-half-over-the-whole",
        ),
        # 57,475 %
        pytest.param(
            SavingCards.build,
            _data(incomes=[4000] + [0] * 11, savings=[2299] + [0] * 11),
            "Planuotų pajamų dalis",
            ("57", "%"),
            id="share-of-planned-incomes-under-a-half",
        ),
        # 0,1 %
        pytest.param(
            SavingCards.build,
            _data(incomes=[100_000] + [0] * 11, savings=[100] + [0] * 11),
            "Planuotų pajamų dalis",
            ("< 1", "%"),
            id="share-of-planned-incomes-a-tenth-of-a-percent",
        ),
        # 0,5 %
        pytest.param(
            SavingCards.build,
            _data(incomes=[100_000] + [0] * 11, savings=[500] + [0] * 11),
            "Planuotų pajamų dalis",
            ("1", "%"),
            id="share-of-planned-incomes-half-a-percent",
        ),
        # 99,4 %
        pytest.param(
            SavingCards.build,
            _data(incomes=[100_000] + [0] * 11, savings=[99_400] + [0] * 11),
            "Planuotų pajamų dalis",
            ("99", "%"),
            id="share-of-planned-incomes-under-the-whole-cut",
        ),
        # 99,5 %
        pytest.param(
            SavingCards.build,
            _data(incomes=[100_000] + [0] * 11, savings=[99_500] + [0] * 11),
            "Planuotų pajamų dalis",
            ("> 99", "%"),
            id="share-of-planned-incomes-the-whole-cut",
        ),
        # 99,6 %
        pytest.param(
            SavingCards.build,
            _data(incomes=[100_000] + [0] * 11, savings=[99_600] + [0] * 11),
            "Planuotų pajamų dalis",
            ("> 99", "%"),
            id="share-of-planned-incomes-near-the-whole",
        ),
        pytest.param(
            SavingCards.build,
            _data(incomes=[100_000] + [0] * 11, savings=[100_000] + [0] * 11),
            "Planuotų pajamų dalis",
            ("100", "%"),
            id="share-of-planned-incomes-the-whole",
        ),
        # 100,4 %
        pytest.param(
            SavingCards.build,
            _data(incomes=[100_000] + [0] * 11, savings=[100_400] + [0] * 11),
            "Planuotų pajamų dalis",
            ("100", "%"),
            id="share-of-planned-incomes-just-over-the-whole",
        ),
        pytest.param(
            ExpenseCards.build,
            MIXED_EXPENSES,
            "Per metus",
            ("204", ""),
            id="year-is-expense-and-necessary-plans",
        ),
        pytest.param(
            ExpenseCards.build,
            MIXED_EXPENSES,
            "Būtinos",
            ("84", ""),
            id="necessary-is-necessary-plans",
        ),
        pytest.param(
            ExpenseCards.build,
            MIXED_EXPENSES,
            "Kasdienės",
            ("120", ""),
            id="everyday-is-non-necessary-types",
        ),
        pytest.param(
            _day_cards,
            _data(
                incomes=INCOMES_FOR_25_PER_DAY,
                per_day=[1000] + [0] * 4 + [3000] + [0] * 6,
            ),
            "Dienos planas šį mėnesį",
            ("30,0", ""),
            id="day-plan-reads-the-given-month",
        ),
        pytest.param(
            _day_cards,
            _data(incomes=INCOMES_FOR_25_PER_DAY, per_day=[123_456] * 12),
            "Dienos planas šį mėnesį",
            ("1.234,6", ""),
            id="day-plan-thousands",
        ),
        # 150 000 ÷ 30 days = 5000 cents
        pytest.param(
            _day_cards,
            _data(incomes=[150_000] * 12, per_day=[3000] * 12),
            "Suma dienai šį mėnesį",
            ("50,0", ""),
            id="sum-per-day-whole-euros",
        ),
        pytest.param(
            _day_cards,
            _data(incomes=[148_500] * 12, per_day=[3000] * 12),
            "Suma dienai šį mėnesį",
            ("49,5", ""),
            id="sum-per-day-a-tenth",
        ),
        # 3 703 800 ÷ 30 days = 123 460 cents
        pytest.param(
            _day_cards,
            _data(incomes=[3_703_800] * 12, per_day=[3000] * 12),
            "Suma dienai šį mėnesį",
            ("1.234,6", ""),
            id="sum-per-day-thousands",
        ),
        pytest.param(
            _day_cards,
            _data(
                incomes=INCOMES_FOR_25_PER_DAY,
                expenses_necessary=[75_000] * 12,
                per_day=[3000] * 12,
            ),
            "Suma dienai šį mėnesį",
            ("0,0", ""),
            id="sum-per-day-zero",
        ),
        # (100 − 100 000) ÷ 30 days = −3330 cents
        pytest.param(
            _day_cards,
            _data(
                incomes=[100] * 12,
                expenses_necessary=[100_000] * 12,
                per_day=[3000] * 12,
            ),
            "Suma dienai šį mėnesį",
            ("-33,3", ""),
            id="sum-per-day-negative",
        ),
    ],
)
def test_a_card_draws_its_figure(build, data, title, drawn):
    card = _card(build(data), title)

    assert (card.value, card.unit) == drawn


def test_expense_cards_a_saving_plan_changes_no_card():
    plans = {
        "expenses_regular": [100_000] * 12,
        "expenses_necessary": [50_000] * 12,
        "necessary": [20_000] * 12,
    }
    savings = [10_000] * 12
    raised_savings = [20_000] + [10_000] * 11

    drawn = [
        [card.value for card in ExpenseCards.build(_data(**plans, savings=saved))]
        for saved in (savings, raised_savings)
    ]

    # Per metus, Būtinos, Kasdienės, Per mėnesį
    assert drawn == [["20.400", "8.400", "12.000", "1.700"]] * 2


def test_expense_cards_no_card_has_an_explanation():
    cards = ExpenseCards.build(MIXED_EXPENSES)

    assert [card.explanation for card in cards] == [()] * 4


@st.composite
def a_day_plan_near_its_sum(draw):
    """A month's incomes, its necessary expenses, which may leave a sum per day of
    nothing or below it, and a Day plan within 60 cents of that sum (a 30-day month)."""
    incomes = draw(st.integers(min_value=30, max_value=10**7))
    necessary = draw(st.integers(min_value=0, max_value=2 * incomes))
    per_day = (incomes - necessary) // 30 + draw(
        st.integers(min_value=-60, max_value=60)
    )

    return incomes, necessary, max(per_day, 1)


# 25,04 and 25,00 both draw 25,0 (Q200); 25,40 draws 25,4 against 25,0 (Q203); a sum of
# 25,31 and a plan of 25,34 both draw 25,3, compared through `drawn_cents` (Q328)
@given(month=a_day_plan_near_its_sum())
@example(month=(75_000, 0, 2500))
@example(month=(75_000, 0, 2000))
@example(month=(75_000, 0, 2504))
@example(month=(75_000, 0, 2505))
@example(month=(75_000, 0, 2540))
@example(month=(75_930, 0, 2534))
# a sum per day of -1,00 against a Day plan of 0,01
@example(month=(75_000, 78_000, 1))
def test_day_cards_a_day_plan_is_over_when_it_draws_above_the_sum_per_day(month):
    incomes, necessary, per_day = month
    data = _data(
        incomes=[incomes] * 12,
        expenses_necessary=[necessary] * 12,
        per_day=[per_day] * 12,
    )

    sum_per_day, day_plan = _day_cards(data)

    above = drawn_euros(day_plan.value) > drawn_euros(sum_per_day.value)
    assert day_plan.state == (HIGH if above else NEUTRAL)
