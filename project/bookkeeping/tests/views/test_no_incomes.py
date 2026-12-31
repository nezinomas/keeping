import json
import re
from datetime import date

import pytest
import time_machine
from django.template.loader import render_to_string
from django.urls import reverse

from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import element, hook, hooks_of, tab_fragment
from ....expenses.tests.factories import ExpenseFactory, ExpenseTypeFactory
from ....journals.tests.factories import JournalFactory
from ....savings.tests.factories import SavingTypeFactory
from ...services import accounts, no_incomes
from ...services.wealth import Wealth
from ..helper import PANEL_TITLE, quiet_build, quiet_syncs, row_tags
from ..signals.helpers import buy, sell, worth

pytestmark = pytest.mark.django_db


def _mark(main_user, titles, savings=False):
    """The journal marks a new expense type per title unnecessary; its types."""
    j = JournalFactory()
    with quiet_build(main_user):
        types = [ExpenseTypeFactory(title=title) for title in titles]
        j.unnecessary_savings = savings
        j.unnecessary_expenses = json.dumps([t.pk for t in types])
        j.save()
    return types


def _cut(expense_type, price=120000):
    with quiet_syncs():
        ExpenseFactory(expense_type=expense_type, price=price, date=date(1999, 5, 1))


@pytest.fixture(name="unnecessary")
def fixture_unnecessary(main_user):
    with quiet_build(main_user):
        SavingTypeFactory()
    cut, _ = _mark(main_user, ["XXX", "YYY"], savings=True)
    _cut(cut)


# its text: test_no_incomes_tip_lists_the_unnecessary_expenses
TIP = element("span", "hint", "tip", "bottom")
# a "?" with its icon: every attribute of its span, its class among them
HINT = TIP + r"([^>]*)>" + element("i", "bi-question-circle") + r"[^>]*></i></span>"


def _said(attrs):
    """A "?"'s words, read by name, their order no behaviour: its tab stop, its tip's
    text, its name and what a screen reader is told; "" for one it lacks."""
    found = dict(re.findall(r'([\w-]+)="([^"]*)"', attrs))
    return tuple(
        found.get(name, "")
        for name in ("tabindex", "data-tip", "aria-label", "aria-description")
    )


# what the cuts' sum is: their tip's last line, and the end of its spoken sentence
AVERAGE = "Paskutinių 6 pilnų mėnesių vidurkis, šis mėnuo neįskaičiuotas."

PANEL_TITLE_OF = rf"<h2 {hook('panel__title')}>{{}}</h2>"


def _marks_nothing(main_user):
    pass


def _marks_a_type_never_spent_on(main_user):
    _mark(main_user, ["XXX"])


def _cuts_an_expense(main_user):
    _cut(*_mark(main_user, ["XXX"]))


def _cuts_a_cent(main_user):
    _cut(*_mark(main_user, ["XXX"]), price=1)


def _cuts_a_type_titled_savings(main_user):
    """Savings unmarked; a marked expense type, titled as the Savings label, spent on."""
    _cut(*_mark(main_user, ["Taupymas"]))


def _cuts_savings_and_a_type_titled_savings(main_user):
    """Both marked and spent on, a neighbour marked too."""
    _, titled_savings = _mark(main_user, ["XXX", "Taupymas"], savings=True)
    _cut(titled_savings)
    with quiet_build(main_user):
        buy(SavingTypeFactory(), 60000, when=date(1999, 5, 1))


def _spends_on_a_type_titled_savings(main_user):
    """Savings marked; an expense type the journal does not mark, titled as the
    Savings label, spent on."""
    _mark(main_user, [], savings=True)
    with quiet_build(main_user):
        titled_savings = ExpenseTypeFactory(title="Taupymas")
    _cut(titled_savings)


def _label(label, cut, after):
    return label


def _cut_figure(label, cut, after):
    return cut


def _tips(label, cut, after):
    """Each tip after the cut by its classes: only the "?" opens one."""
    return [
        hooks_of(classes, "hint", "tip", "bottom")
        for classes in re.findall(r'class="([^"]*\btip\b[^"]*)"', after)
    ]


def _hints(label, cut, after):
    """The "?"s drawn whole: a tab stop, the tip, its words for a screen reader, the
    icon."""
    return sum(
        stop == "0" and all(words)
        for stop, *words in map(_said, re.findall(HINT, after))
    )


def _closing_words(label, cut, after):
    """Each "?"'s last line in the bubble, and the last sentence a screen reader is
    given."""
    return [
        (tip.splitlines()[-1], said.split(". ")[-1])
        for _, tip, _, said in map(_said, re.findall(HINT, after))
    ]


HINTED = [("bottom", "hint", "tip")]


# label, muted figure, "?", one part a row; a cent over six rounds to a cut of 0,
# drawn "0", not the empty mark (Q193)
@time_machine.travel("1999-06-15")
@pytest.mark.parametrize(
    "journal, part, expected",
    [
        pytest.param(
            _marks_nothing, _label, "Nebūtinos išlaidos", id="label-nothing-marked"
        ),
        pytest.param(
            _marks_a_type_never_spent_on,
            _label,
            "Nebūtinos išlaidos",
            id="label-nothing-cut",
        ),
        pytest.param(_cuts_an_expense, _label, "Nebūtinos išlaidos", id="label-a-cut"),
        pytest.param(
            _cuts_a_cent,
            _label,
            "Nebūtinos išlaidos",
            id="label-a-cut-rounding-to-0",
        ),
        pytest.param(_marks_nothing, _cut_figure, NOTHING, id="cut-nothing-marked"),
        pytest.param(
            _marks_a_type_never_spent_on, _cut_figure, NOTHING, id="cut-nothing-cut"
        ),
        pytest.param(_cuts_an_expense, _cut_figure, "200", id="cut-a-cut"),
        pytest.param(_cuts_a_cent, _cut_figure, "0", id="cut-a-cut-rounding-to-0"),
        pytest.param(
            _spends_on_a_type_titled_savings,
            _cut_figure,
            NOTHING,
            id="cut-an-unmarked-type-titled-savings",
        ),
        pytest.param(
            _cuts_a_type_titled_savings,
            _cut_figure,
            "200",
            id="cut-a-marked-type-titled-savings",
        ),
        # 1200 of the type and 600 of Savings: the name they share is one word in the
        # tip, never one sum
        pytest.param(
            _cuts_savings_and_a_type_titled_savings,
            _cut_figure,
            "300",
            id="cut-savings-and-a-type-titled-savings",
        ),
        pytest.param(_marks_nothing, _tips, [], id="tips-nothing-marked"),
        pytest.param(
            _marks_a_type_never_spent_on, _tips, HINTED, id="tips-nothing-cut"
        ),
        pytest.param(_cuts_an_expense, _tips, HINTED, id="tips-a-cut"),
        pytest.param(_cuts_a_cent, _tips, HINTED, id="tips-a-cut-rounding-to-0"),
        pytest.param(_marks_nothing, _hints, 0, id="hints-nothing-marked"),
        pytest.param(_marks_a_type_never_spent_on, _hints, 1, id="hints-nothing-cut"),
        pytest.param(_cuts_an_expense, _hints, 1, id="hints-a-cut"),
        pytest.param(_cuts_a_cent, _hints, 1, id="hints-a-cut-rounding-to-0"),
        pytest.param(
            _marks_a_type_never_spent_on,
            _closing_words,
            [(AVERAGE, AVERAGE)],
            id="closing-words-nothing-cut",
        ),
    ],
)
def test_no_incomes_head_reads_its_parts_in_order(
    client_logged, main_user, journal, part, expected
):
    journal(main_user)

    content = tab_fragment(client_logged, reverse("bookkeeping:tab_overview"))
    heads = re.findall(
        PANEL_TITLE
        + rf"<div {hook('table-responsive')}>\s*"
        + element("table", "main", "striped", "hover")
        + r"[^>]*>\s*<thead>\s*<tr>\s*"
        + r"<th>(.*?)</th>",
        content,
        re.S,
    )

    assert [
        part(*parts)
        for title, head in heads
        if title == "Be pajamų"
        for parts in re.findall(
            r"^([^<]*?) "
            + element("span", "main__figure", "main__figure--muted")
            + r"[^>]*>([^<]*)</span>(.*)",
            head,
            re.S,
        )
    ] == [expected]


def test_no_incomes_head_names_the_money_each_column_reaches(client_logged):
    content = tab_fragment(client_logged, reverse("bookkeeping:tab_overview"))

    panel = re.split(PANEL_TITLE_OF.format("Be pajamų"), content)[1]
    head = panel.split("<thead>")[1].split("</thead>")[0]
    heads = re.findall(r"<th\b[^>]*>([^<]*?) " + HINT + "</th>", head)

    # each letter header's label, its tip's lines, the hint's name and what a screen
    # reader is told: a tip explains only its own header's letters
    money = "€ – Sąskaitose esantys pinigai"
    funds = "F – Fondai/Akcijos"
    pensions = "P – Pensijų fondai"
    assert [
        (label, stop, tip.splitlines(), name, said)
        for label, (stop, tip, name, said) in (
            (label, _said(attrs)) for label, attrs in heads
        )
    ] == [
        ("€ + F", "0", [money, funds], "€ + F", f"{money}, {funds}"),
        (
            "€ + F + P",
            "0",
            [money, funds, pensions],
            "€ + F + P",
            f"{money}, {funds}, {pensions}",
        ),
    ]


def test_no_incomes_panel_ends_with_its_table(client_logged):
    content = tab_fragment(client_logged, reverse("bookkeeping:tab_overview"))

    panel = re.split(PANEL_TITLE_OF.format("Be pajamų"), content)[1]
    body = panel.split("</section>")[0]

    # nothing after the table's box: no legend, and a Panel with no table goes red too
    assert body.rsplit("</table>", 1)[-1].split() == ["</div>"]


def test_no_incomes_table_pins_no_head(client_logged):
    content = tab_fragment(client_logged, reverse("bookkeeping:tab_overview"))

    panel = re.split(PANEL_TITLE_OF.format("Be pajamų"), content)[1]
    classes = re.search(r'<table class="([^"]*)"', panel)[1]

    # a paper table, its head not pinned: three rows under their Panel's title
    assert hooks_of(classes, "main", "sticky-table") == ("main",)


@time_machine.travel("1999-06-15")
def test_no_incomes_tip_names_savings_once_beside_a_type_so_titled(
    main_user, client_logged
):
    _cuts_savings_and_a_type_titled_savings(main_user)

    content = tab_fragment(client_logged, reverse("bookkeeping:tab_overview"))
    tips = [_said(attrs) for attrs in re.findall(HINT, content)]

    cuts = "Nebūtinos išlaidos, kurių galima atsisakyti"
    assert [
        (tip.splitlines()[1:], said) for _, tip, _, said in tips if tip.startswith(cuts)
    ] == [(["- Taupymas", "- XXX", AVERAGE], f"{cuts}: Taupymas, XXX. {AVERAGE}")]


def test_no_incomes_tip_lists_the_unnecessary_expenses(client_logged, unnecessary):
    content = tab_fragment(client_logged, reverse("bookkeeping:tab_overview"))
    tips = [_said(attrs) for attrs in re.findall(HINT, content)]

    # the bubble's lines, the hint's name and the one sentence a screen reader is given
    cuts = "Nebūtinos išlaidos, kurių galima atsisakyti"
    assert [
        (stop, tip.splitlines(), name, said)
        for stop, tip, name, said in tips
        if tip.startswith("Nebūtinos išlaidos")
    ] == [
        (
            "0",
            [f"{cuts}:", "- XXX", "- YYY", "- Taupymas", AVERAGE],
            cuts,
            f"{cuts}: XXX, YYY, Taupymas. {AVERAGE}",
        )
    ]


# each cell a figure, by the shared hook, and its state
FILLED = (("main__figure",), [""])
EMPTY = (("main__figure",), ["empty"])


# a money row reads euros, a months row one decimal; a zero is the empty mark, and a
# months row over no spending is blank
@pytest.mark.parametrize(
    "unit, money_fund, cells",
    [
        pytest.param("money", 11, [(FILLED, "0,11"), (FILLED, "0,22")], id="money"),
        pytest.param("months", 11, [(FILLED, "11,0"), (FILLED, "22,0")], id="months"),
        pytest.param("money", 0, [(EMPTY, NOTHING), (FILLED, "0,22")], id="money-zero"),
        pytest.param(
            "months", 0.0, [(EMPTY, NOTHING), (FILLED, "22,0")], id="months-zero"
        ),
        pytest.param("blank", 11, [(EMPTY, ""), (EMPTY, "")], id="months-blank"),
        # a figure that reads 0,0 is the empty mark, as CONTEXT's "–" when they read 0
        pytest.param(
            "months", 0.001, [(EMPTY, NOTHING), (FILLED, "22,0")], id="months-tiny"
        ),
        # its state read at one decimal too, where two would hold a figure
        pytest.param(
            "months", 0.04, [(EMPTY, NOTHING), (FILLED, "22,0")], id="months-tenths"
        ),
        pytest.param(
            "months", 0.05, [(FILLED, "0,1"), (FILLED, "22,0")], id="months-half"
        ),
    ],
)
def test_no_incomes_row_reads_its_unit(unit, money_fund, cells):
    row = {
        "title": "x",
        "money_fund": money_fund,
        "money_fund_pension": 22,
        "unit": unit,
    }
    actual = render_to_string(
        "bookkeeping/includes/no_incomes.html", {"no_incomes": [row]}
    )

    assert [
        ((hooks, re.findall(r'data-cell="(\w*)"', rest)), text)
        for (hooks, rest), text in row_tags(actual, "x")
    ] == cells


def _fresh(kind):
    """Bought for 1 000,00, worth 700,00 on 1 March: the account is at -1 000,00."""
    fund = SavingTypeFactory(title="Fresh", type=kind)
    buy(fund, 100000)
    worth(fund, 70000, month=3, day=1)


def _stale(kind):
    """Worth 1 000,00 on 1 March, then 400,00 sold in June: the account is at -600,00,
    and the worth is stale."""
    fund = SavingTypeFactory(title="Stale", type=kind)
    buy(fund, 100000)
    worth(fund, 100000, month=3, day=1)
    sell(fund, 40000)


def _over_three_years(kind):
    """Two funds, each bought for 1 000,00 in 1998 and worth 100,00, then 300,00, then
    900,00 at the end of 1998, 1999 and 2000: 1999 reads 600,00 of worth, and the
    account is at -2 000,00."""
    for title in ("First", "Second"):
        fund = SavingTypeFactory(title=title, type=kind)
        buy(fund, 100000, when=date(1998, 1, 1))
        for year, price in ((1998, 10000), (1999, 30000), (2000, 90000)):
            worth(fund, price, year=year)


# a fresh worth counts by its fund's type, its year's alone, every fund summed; a stale
# one counts as zero
@pytest.mark.parametrize(
    "seed, kind, money_fund, money_fund_pension",
    [
        pytest.param(_fresh, "funds", -30000, -30000, id="fresh-funds"),
        pytest.param(_fresh, "shares", -30000, -30000, id="fresh-shares"),
        pytest.param(_fresh, "pensions", -100000, -30000, id="fresh-pensions"),
        pytest.param(_stale, "funds", -60000, -60000, id="stale-funds"),
        pytest.param(_stale, "pensions", -60000, -60000, id="stale-pensions"),
        pytest.param(_over_three_years, "funds", -140000, -140000, id="years-funds"),
        pytest.param(
            _over_three_years, "pensions", -200000, -140000, id="years-pensions"
        ),
    ],
)
def test_a_worth_counts_by_its_fund_type_and_year_until_it_goes_stale(
    main_user, seed, kind, money_fund, money_fund_pension
):
    with quiet_build(main_user):
        seed(kind)

    account_sum = accounts.load_service(main_user, 1999).total_row.balance

    wealth = Wealth.load(main_user, 1999, account_sum)
    marks = no_incomes.Marks.of_journal(main_user.journal)
    today = date(1999, 6, 1)
    actual = no_incomes.load_service(main_user, today, wealth, marks)["no_incomes"][0]

    assert (actual["money_fund"], actual["money_fund_pension"]) == (
        money_fund,
        money_fund_pension,
    )
