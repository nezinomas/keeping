import json
import re
from contextlib import nullcontext
from datetime import date
from functools import cache

import pytest
import time_machine
from django.urls import reverse

from ...accounts.tests.factories import AccountFactory
from ...bookkeeping.tests.helper import quiet_build, quiet_syncs
from ...core.lib.money_cells import NOTHING
from ...core.tests.utils import (
    FIGURE_STATE,
    FOLD_SWITCH,
    FOLDED,
    PAPER_PARTS,
    acts_both_ways,
    both_ways,
    closed_fold,
    count_queries,
    delete_question,
    divider,
    element,
    field_errors,
    field_value,
    flat_figure_cells,
    form_posts_to,
    head_cells,
    hook,
    lead_cell_forms,
    lead_text,
    paper_page_parts,
    quick_add_pills,
    select_year,
    tab_fragment,
    view_for,
)
from ...pensions.tests.factories import PensionFactory, PensionTypeFactory
from .. import models, views
from ..services.model_services import SavingTypeModelService
from ..tabs import TABS
from .factories import Saving, SavingFactory, SavingTypeFactory

pytestmark = pytest.mark.django_db


TAB_TITLES = {
    "savings": "Taupymas",
    "funds": "Fondai",
    "pensions": "II pakopa",
    "pension_funds": "II pakopos fondai",
}


@pytest.mark.parametrize("tab", TABS, ids=lambda tab: tab.name)
@pytest.mark.parametrize(
    "headers, whole",
    [({}, True), ({"HX-Request": "true"}, False)],
    ids=["page", "fragment"],
)
def test_a_tab_is_the_whole_paper_page_unless_htmx_asks(
    client_logged, tab, headers, whole
):
    content = client_logged.get(tab.url, headers=headers).content.decode()

    assert f"<title>Taupymas | {TAB_TITLES[tab.name]}</title>" in content
    assert paper_page_parts(content) == dict.fromkeys(PAPER_PARTS, whole)


# each row in a Fund and from an Account of its own, so a read per owner grows
A_ROW_OF_ITS_OWN = {
    "savings": lambda i: SavingFactory(
        saving_type=SavingTypeFactory(title=f"F{i}"),
        account=AccountFactory(title=f"A{i}"),
    ),
    "funds": lambda i: (
        SavingTypeFactory(title=f"Open{i}"),
        SavingTypeFactory(title=f"Closed{i}", closed=1990),
    ),
    "pensions": lambda i: PensionFactory(
        pension_type=PensionTypeFactory(title=f"P{i}")
    ),
    "pension_funds": lambda i: PensionTypeFactory(title=f"P{i}"),
}
# the titles a row of each tab draws, in the order it is built
TITLES_OF_ITS_OWN = {
    "savings": lambda i: [f"F{i}"],
    "funds": lambda i: [f"Open{i}", f"Closed{i}"],
    "pensions": lambda i: [f"P{i}"],
    "pension_funds": lambda i: [f"P{i}"],
}
# a Pension fund's save syncs its pensions alone, six over the seed: two quiet builds
# close on as many syncs, accounts and savings among them (a Fund's save syncs two)
QUIET_SEED = frozenset({"savings", "funds", "pensions"})


@pytest.mark.parametrize("tab", TABS, ids=lambda tab: tab.name)
def test_tab_query_count_does_not_grow_with_the_rows(main_user, client_logged, tab):
    a_row_of_its_own = A_ROW_OF_ITS_OWN[tab.name]

    drawn = []

    def tab_queries():
        def draw():
            drawn.append(tab_fragment(client_logged, tab.url))

        return count_queries(draw)

    def build(numbers):
        with quiet_build(main_user) if tab.name in QUIET_SEED else nullcontext():
            for i in numbers:
                a_row_of_its_own(i)

    build(range(2))
    two = tab_queries()

    build(range(2, 6))
    six = tab_queries()

    seeded = [title for i in range(6) for title in TITLES_OF_ITS_OWN[tab.name](i)]
    drawn_titles = [
        title
        for title in seeded
        if re.search(rf">(?:<s>)?{title}</(?:td|button|s)>", drawn[-1])
    ]
    assert (six, drawn_titles) == (two, seeded)


ROW_START = r'<tr [^>]*class="([^"]*)">'
# the date in a row's Lead cell, the edit link's text, up to the end of the cell
DATE = r"\s*" + lead_text("main__date")
NAME = rf"\s*<td {hook('main__name')}>([^<]*)</td>"
FOLD = rf"\s*<td {hook('main__fold')}>([^<]*)</td>"
PRICE = rf'\s*<td {hook("main__figure")} data-cell="[^"]*">([^<]*)</td>'
FEE = (
    r"\s*"
    + element("td", "main__figure", "main__fold")
    + r' class="[^"]*" data-cell="[^"]*">([^<]*)</td>'
)
SAVING_ROW = re.compile(ROW_START + DATE + NAME + FOLD + FOLD + PRICE + FEE)


TAB_PENSIONS = "/savings/pensions/"
PENSION_ROW = re.compile(ROW_START + DATE + NAME + FOLD + PRICE + FEE)


# each tab of Savings or Pensions, what builds one of its rows, and the row it draws
DATED_TABS = {
    "savings": ("/savings/", SavingFactory, SAVING_ROW),
    "pensions": (TAB_PENSIONS, PensionFactory, PENSION_ROW),
}


def dated_rows(row, content):
    """Each row's cells, its first the month divider it carries or ""."""
    return [
        (divider(classes), *cells)
        for classes, *cells in row.findall(flat_figure_cells(content))
    ]


def _saving(on, name, price, **owner):
    SavingFactory(
        date=date.fromisoformat(on),
        saving_type=SavingTypeFactory(title=f"Fund {name}", **owner),
        account=AccountFactory(title=f"Account {name}", **owner),
        remark=f"remark {name}",
        price=price,
        fee=price // 10,
    )


def _pension(on, name, price, **owner):
    PensionFactory(
        date=date.fromisoformat(on),
        pension_type=PensionTypeFactory(title=f"Fund {name}", **owner),
        remark=f"remark {name}",
        price=price,
        fee=price // 10,
    )


@pytest.mark.parametrize(
    "tab, build, head, rows",
    [
        pytest.param(
            "savings",
            _saving,
            [
                ((), "Data"),
                (("main__name",), "Fondas"),
                (("main__fold",), "Iš sąskaitos"),
                (("main__fold",), "Pastaba"),
                ((), "Suma"),
                (("main__fold",), "Mokesčiai"),
            ],
            [
                ("", "1999-03-09", "Fund A", "Account A", "remark A", "1,00", "0,10"),
                ("", "1999-03-02", "Fund B", "Account B", "remark B", "2,00", "0,20"),
                (
                    "table-group-divider",
                    "1999-01-05",
                    "Fund C",
                    "Account C",
                    "remark C",
                    "3,00",
                    "0,30",
                ),
            ],
            id="savings",
        ),
        pytest.param(
            "pensions",
            _pension,
            [
                ((), "Data"),
                (("main__name",), "Fondas"),
                (("main__fold",), "Pastaba"),
                ((), "Suma"),
                (("main__fold",), "Mokesčiai"),
            ],
            [
                ("", "1999-03-09", "Fund A", "remark A", "1,00", "0,10"),
                ("", "1999-03-02", "Fund B", "remark B", "2,00", "0,20"),
                (
                    "table-group-divider",
                    "1999-01-05",
                    "Fund C",
                    "remark C",
                    "3,00",
                    "0,30",
                ),
            ],
            id="pensions",
        ),
    ],
)
def test_a_dated_tab_lists_the_years_rows_newest_first(
    client_logged, main_user, second_user, tab, build, head, rows
):
    select_year(main_user, 1999)
    with quiet_syncs():
        build("1999-01-05", "C", 300)
        build("1999-03-09", "A", 100)
        build("1999-03-02", "B", 200)
        build("2000-01-01", "D", 400)
        build("1999-02-01", "E", 500, journal=second_user.journal)
    tab_url, _, row = DATED_TABS[tab]

    content = tab_fragment(client_logged, tab_url)

    assert (head_cells(content), dated_rows(row, content)) == (head, rows)


# a price of 0,05 pays a fee of 0: the fee is the empty mark beside the price
@pytest.mark.parametrize(
    "tab, build",
    [
        pytest.param("savings", _saving, id="savings"),
        pytest.param("pensions", _pension, id="pensions"),
    ],
)
def test_a_dated_tabs_zero_fee_draws_the_empty_mark(client_logged, tab, build):
    build("1999-01-05", "A", 5)

    content = flat_figure_cells(tab_fragment(client_logged, DATED_TABS[tab][0]))

    assert re.findall(FIGURE_STATE, content) == [("", "0,05"), ("empty", NOTHING)]


@time_machine.travel("2000-01-01")
def test_saving_load_new_form(client_logged, main_user):
    main_user.year = 1999
    main_user.save()
    url = reverse("savings:new")

    response = client_logged.get(url)

    actual = response.content.decode("utf-8")

    assert form_posts_to(actual, "generic-form") == url
    assert (
        field_value(actual, "date"),
        field_value(actual, "price"),
        field_value(actual, "fee"),
    ) == ("1999-01-01", "", "")


@time_machine.travel("1999-1-1")
def test_saving_save(client_logged):
    a = AccountFactory(title="Kasa")
    i = SavingTypeFactory(title="Fondas A")

    data = {
        "date": "1999-01-01",
        "price": "0.01",
        "fee": "2",
        "account": a.pk,
        "saving_type": i.pk,
    }

    url = reverse("savings:new")

    response = client_logged.post(url, data, follow=True)

    actual = response.content.decode("utf-8")

    assert dated_rows(SAVING_ROW, actual) == [
        ("", "1999-01-01", "Fondas A", "Kasa", "", "0,01", "2,00")
    ]


@pytest.mark.parametrize(
    "url, data, errors, model",
    [
        pytest.param(
            "/savings/new/",
            {"date": "x", "price": "x", "fee": "x", "account": "x", "saving_type": "x"},
            [
                ("date", "Įveskite tinkamą datą."),
                (
                    "account",
                    "Pasirinkite tinkamą reikšmę. Parinkta reikšmė nėra galima.",
                ),
                (
                    "saving_type",
                    "Pasirinkite tinkamą reikšmę. Parinkta reikšmė nėra galima.",
                ),
                ("price", "Įveskite skaičių."),
                ("price", "Laukeliai `Suma` ir `Mokestis` abu negali būti tušti."),
                ("fee", "Įveskite skaičių."),
                ("fee", "Laukeliai `Suma` ir `Mokestis` abu negali būti tušti."),
            ],
            models.Saving,
            id="saving",
        ),
        pytest.param(
            "/savings/type/new/",
            {"title": ""},
            [
                ("title", "Šis laukas yra privalomas."),
                ("type", "Šis laukas yra privalomas."),
                ("fee_source", "Šis laukas yra privalomas."),
            ],
            models.SavingType,
            id="fund",
        ),
    ],
)
def test_invalid_data_is_refused_with_its_errors(
    client_logged, url, data, errors, model
):
    response = client_logged.post(url, data)

    assert (field_errors(response.content.decode()), model.objects.count()) == (
        errors,
        0,
    )


def test_savings_load_update_form(client_logged):
    obj = SavingFactory()

    url = reverse("savings:update", kwargs={"pk": obj.pk})
    response = client_logged.get(url)
    form = response.content.decode("utf-8")

    assert form_posts_to(form, "generic-form") == url
    assert re.findall(
        r'<button type="submit" id="_close"[^>]*>\s*([^<]*?)\s*</button>', form
    ) == ["Atnaujinti ir uždaryti"]


# a stored zero shows as an empty field
@pytest.mark.parametrize(
    "price, fee, shown_price, shown_fee",
    [(1, 1, "0.01", "0.01"), (1, 0, "0.01", ""), (0, 1, "", "0.01")],
    ids=["both", "no_fee", "no_price"],
)
def test_savings_load_update_form_field_values(
    client_logged, price, fee, shown_price, shown_fee
):
    obj = SavingFactory(
        date=date(1999, 1, 3),
        price=price,
        fee=fee,
        remark="Pastaba",
        account=AccountFactory(title="Kasa"),
        saving_type=SavingTypeFactory(title="Fondas A"),
    )

    url = reverse("savings:update", kwargs={"pk": obj.pk})
    content = client_logged.get(url).content.decode()

    selected = re.findall(r'<option value="\d+" selected>([^<]*)</option>', content)
    assert (
        field_value(content, "date"),
        field_value(content, "price"),
        field_value(content, "fee"),
        selected,
        bool(re.search(r'<textarea name="remark"[^>]*>\s*Pastaba</textarea>', content)),
    ) == ("1999-01-03", shown_price, shown_fee, ["Kasa", "Fondas A"], True)


@pytest.mark.parametrize(
    "today, posted, fee, stored_fee, listed, notices",
    [
        pytest.param(
            "1999-12-31", "1999-12-31", "0.01", 1, ["1999-12-31"], [], id="fee_001"
        ),
        pytest.param(
            "1999-12-31", "1999-12-31", "4.89", 489, ["1999-12-31"], [], id="fee_489"
        ),
        pytest.param(
            "2011-01-01",
            "2010-12-31",
            "0.01",
            1,
            [],
            ["1999 metais įrašų nėra."],
            id="to_another_year",
        ),
    ],
)
def test_saving_update(
    client_logged, main_user, today, posted, fee, stored_fee, listed, notices
):
    main_user.year = 1999
    main_user.save()
    saving = SavingFactory()

    data = {
        "price": "0.01",
        "fee": fee,
        "date": posted,
        "remark": "Pastaba",
        "account": saving.account.pk,
        "saving_type": saving.saving_type.pk,
    }
    url = reverse("savings:update", kwargs={"pk": saving.pk})

    with time_machine.travel(today):
        response = client_logged.post(url, data, follow=True)

    content = response.content.decode()
    stored = Saving.objects.filter(pk=saving.pk).values_list(
        "date", "price", "fee", "remark"
    )
    assert (
        [row[1] for row in dated_rows(SAVING_ROW, content)],
        re.findall(element("div", "alert") + r"[^>]*>\s*([^<]*?)\s*</div>", content),
        list(stored),
    ) == (listed, notices, [(date.fromisoformat(posted), 1, stored_fee, "Pastaba")])


def _other_journals_saving(journal):
    return SavingFactory(
        saving_type=SavingTypeFactory(title="yyy", journal=journal),
        account=AccountFactory(title="A2", journal=journal),
        price=666,
    )


def _other_journals_fund(journal):
    return SavingTypeFactory(title="yyy", journal=journal)


@pytest.mark.parametrize(
    "url_name, other_row",
    [
        pytest.param("savings:update", _other_journals_saving, id="update"),
        pytest.param("savings:delete", _other_journals_saving, id="delete"),
        pytest.param("savings:type_update", _other_journals_fund, id="type_update"),
    ],
)
def test_a_form_does_not_load_another_journals_row(
    client_logged, second_user, url_name, other_row
):
    SavingFactory(
        saving_type=SavingTypeFactory(title="xxx"), account=AccountFactory(title="a1")
    )
    other = other_row(second_user.journal)

    response = client_logged.get(reverse(url_name, kwargs={"pk": other.pk}))

    assert response.status_code == 404


@pytest.mark.parametrize(
    "price, fee, shown_price, shown_fee",
    [
        pytest.param(7777, 8888, "77,77", "88,88", id="cents"),
        pytest.param(100_000_000, 100_000, "1.000.000,00", "1.000,00", id="thousands"),
    ],
)
@pytest.mark.parametrize("tab_url, factory, row", DATED_TABS.values(), ids=DATED_TABS)
@time_machine.travel("1999-1-1")
def test_a_dated_tab_shows_prices_converted(
    client_logged, tab_url, factory, row, price, fee, shown_price, shown_fee
):
    factory(price=price, fee=fee)

    (cells,) = dated_rows(row, tab_fragment(client_logged, tab_url))

    assert cells[-2:] == (shown_price, shown_fee)


@pytest.mark.parametrize(
    "tab_url, factory", [tab[:2] for tab in DATED_TABS.values()], ids=DATED_TABS
)
@pytest.mark.parametrize(
    "rows, shown",
    [pytest.param(0, True, id="empty"), pytest.param(1, False, id="listed")],
)
def test_a_dated_tab_names_its_empty_year(
    client_logged, main_user, tab_url, factory, rows, shown
):
    main_user.year = 1999
    main_user.save()
    for _ in range(rows):
        factory()

    actual = tab_fragment(client_logged, tab_url)

    notice = rf"<div {hook('alert')}>\s*1999 metais įrašų nėra\.\s*</div>"
    assert bool(re.search(notice, actual)) == shown


def test_view_saving_delete_load_form(client_logged):
    p = SavingFactory(
        date=date(1999, 1, 3), saving_type=SavingTypeFactory(title="Fondas A")
    )

    url = reverse("savings:delete", kwargs={"pk": p.pk})
    response = client_logged.get(url)

    form = response.content.decode("utf-8")

    assert form_posts_to(form, "delete-form") == url
    assert delete_question(form) == ["1999-01-03: Fondas A"]


def test_view_saving_delete(client_logged):
    p = SavingFactory()

    url = reverse("savings:delete", kwargs={"pk": p.pk})

    client_logged.post(url, follow=True)

    assert models.Saving.objects.all().count() == 0


def test_savings_delete_other_journal_post_form(client_logged, second_user):
    it2 = SavingTypeFactory(title="yyy", journal=second_user.journal)
    i2 = SavingFactory(
        saving_type=it2,
        account=AccountFactory(title="A2", journal=second_user.journal),
        price=666,
    )

    url = reverse("savings:delete", kwargs={"pk": i2.pk})
    client_logged.post(url, follow=True)

    assert Saving.objects.all().count() == 1


TAB_FUNDS = "/savings/funds/"
FUND_HEADER = [(("main__name",), "Fondas")]


def _funds_tab(content):
    return closed_fold(content, "Uždaryti fondai")


def _struck(title, year):
    return (title, True, f"uždaryta {year}")


def _open(*titles):
    return [(title, False, "") for title in titles]


@pytest.mark.parametrize(
    "year, parts",
    [
        pytest.param(
            2022,
            [
                (
                    "",
                    FUND_HEADER,
                    _open("Delta", "Zeta", "Beta", "Alpha", "Edge", "Mid", "Late"),
                ),
                FOLD_SWITCH,
                (
                    FOLDED,
                    FUND_HEADER,
                    [
                        _struck("Young", 2019),
                        _struck("Old", 2021),
                        _struck("Ancient", 2021),
                    ],
                ),
            ],
            id="closed_before",
        ),
        pytest.param(
            2019,
            [
                (
                    "",
                    FUND_HEADER,
                    _open(
                        *["Delta", "Zeta", "Beta", "Alpha", "Young", "Old"],
                        "Ancient",
                        *["Edge", "Mid", "Late"],
                    ),
                )
            ],
            id="none_closed_before",
        ),
    ],
)
def test_the_funds_tab_lists_the_open_then_folds_the_closed(
    client_logged, main_user, second_user, year, parts
):
    select_year(main_user, year)
    with quiet_syncs():
        SavingTypeFactory(title="Alpha", type="shares")
        SavingTypeFactory(title="Zeta", type="funds")
        SavingTypeFactory(title="Delta", type="funds")
        SavingTypeFactory(title="Beta", type="pensions")
        SavingTypeFactory(title="Late", type="funds", closed=2025)
        SavingTypeFactory(title="Mid", type="shares", closed=2024)
        SavingTypeFactory(title="Edge", type="pensions", closed=2022)
        SavingTypeFactory(title="Ancient", type="shares", closed=2021)
        SavingTypeFactory(title="Old", type="pensions", closed=2021)
        SavingTypeFactory(title="Young", type="funds", closed=2019)
        SavingTypeFactory(title="Foreign", journal=second_user.journal)

    content = client_logged.get(TAB_FUNDS).content.decode()

    assert _funds_tab(content) == parts


# the update renames a fund of its own, so either save leaves one fund but YYY
FUND_SAVES = [
    pytest.param(lambda: reverse("savings:type_new"), id="new"),
    pytest.param(
        lambda: reverse(
            "savings:type_update", kwargs={"pk": SavingTypeFactory(title="XXX").pk}
        ),
        id="update",
    ),
]


@pytest.mark.parametrize("url_of", FUND_SAVES)
def test_a_fund_form_loads(client_logged, url_of):
    url = url_of()

    actual = client_logged.get(url).content.decode()

    assert form_posts_to(actual, "generic-form") == url


@pytest.mark.parametrize("url_of", FUND_SAVES)
@pytest.mark.parametrize(
    "closed, stored, parts",
    [
        pytest.param(
            "",
            None,
            [
                ("", FUND_HEADER, _open("TTT")),
                FOLD_SWITCH,
                (FOLDED, FUND_HEADER, [_struck("YYY", 1111)]),
            ],
            id="open",
        ),
        pytest.param(
            "1998",
            1998,
            [
                "1999 metais įrašų nėra.",
                FOLD_SWITCH,
                (FOLDED, FUND_HEADER, [_struck("YYY", 1111), _struck("TTT", 1998)]),
            ],
            id="closed_before_the_year",
        ),
    ],
)
def test_a_fund_save_lands_on_the_funds_tab_drawing_it(
    client_logged, main_user, url_of, closed, stored, parts
):
    main_user.year = 1999
    main_user.save()
    SavingTypeFactory(title="YYY", closed=1111)
    data = {"title": "TTT", "type": "pensions", "fee_source": "account"}

    response = client_logged.post(url_of(), data | {"closed": closed}, follow=True)

    assert response.redirect_chain == [(TAB_FUNDS, 302)]
    assert models.SavingType.objects.exclude(title="YYY").values_list(
        "title", "type", "fee_source", "closed"
    ).get() == ("TTT", "pensions", "account", stored)
    assert _funds_tab(response.content.decode()) == parts


TAB_PENSION_FUNDS = "/savings/pension-funds/"


@pytest.mark.parametrize(
    "titles, parts",
    [
        pytest.param(
            ["Beta", "Alpha"], [("", FUND_HEADER, _open("Alpha", "Beta"))], id="listed"
        ),
        pytest.param([], ["1999 metais įrašų nėra."], id="none"),
    ],
)
def test_the_pension_funds_tab_lists_every_fund_by_title(
    client_logged, main_user, second_user, titles, parts
):
    main_user.year = 1999
    main_user.save()
    for title in titles:
        PensionTypeFactory(title=title)
    PensionTypeFactory(title="Foreign", journal=second_user.journal)

    content = client_logged.get(TAB_PENSION_FUNDS).content.decode()

    assert _funds_tab(content) == parts


def test_type_new_and_update_with_the_receiver_connected(client_logged):
    account = AccountFactory(title="IB")
    data = {"title": "VALL", "type": "funds", "fee_source": "investment"}

    client_logged.post(reverse("savings:type_new"), data, follow=True)
    saving_type = models.SavingType.objects.get(title="VALL")
    SavingFactory(account=account, saving_type=saving_type, price=200, fee=3)

    url = reverse("savings:type_update", kwargs={"pk": saving_type.pk})
    client_logged.post(url, data | {"fee_source": "account"}, follow=True)

    assert account.accounts_balance.get(year=1999).expenses == 203


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            lambda rf, u: view_for(rf, u, views.TabSavings).get_queryset(),
            id="tab",
        ),
        pytest.param(lambda rf, u: SavingTypeModelService(u).items(), id="types"),
        pytest.param(
            lambda rf, u: view_for(rf, u, views.TabPensions).get_queryset(),
            id="pension_tab",
        ),
    ],
)
def test_a_user_with_no_year_raises(rf, main_user, call):
    main_user.year = None

    with pytest.raises(ValueError, match="has no year"):
        call(rf, main_user)


# each row's tab, what builds it under a title of its own, and the forms its acts open
ROW_FORMS = {
    "saving": (
        "savings:index",
        lambda title: SavingFactory(saving_type=SavingTypeFactory(title=title)),
        lead_cell_forms("savings:update", "savings:delete"),
    ),
    "fund": (
        "savings:tab_funds",
        lambda title: SavingTypeFactory(title=title),
        lead_cell_forms("savings:type_update"),
    ),
    "closed_fund": (
        "savings:tab_funds",
        lambda title: SavingTypeFactory(title=title, closed=1998),
        lead_cell_forms("savings:type_update"),
    ),
    "pension": (
        "savings:tab_pensions",
        lambda title: PensionFactory(pension_type=PensionTypeFactory(title=title)),
        lead_cell_forms("pensions:update", "pensions:delete"),
    ),
    "pension_fund": (
        "savings:tab_pension_funds",
        lambda title: PensionTypeFactory(title=title),
        lead_cell_forms("pensions:type_update"),
    ),
}


@pytest.mark.parametrize(
    "tab_url, factory, forms", ROW_FORMS.values(), ids=ROW_FORMS.keys()
)
def test_a_rows_first_cell_opens_its_own_forms(client_logged, tab_url, factory, forms):
    # two rows, so one url shared by every row shows; their order is not this test's
    records = [factory(title) for title in ("Fondas A", "Fondas B")]

    content = tab_fragment(client_logged, reverse(tab_url))

    assert acts_both_ways(content, sorted) == both_ways(
        sorted(acts for record in records for acts in forms(record.pk))
    )


def test_quick_add_offers_its_pill(client_logged):
    content = client_logged.get(reverse("savings:index")).content.decode()

    assert quick_add_pills(content) == [
        ("button", "savings", 'hx-get="/savings/new/"', "Pridėti taupymą"),
        ("button", "funds", 'hx-get="/savings/type/new/"', "Pridėti fondą"),
        ("button", "pensions", 'hx-get="/pensions/new/"', "Pridėti įmoką"),
        (
            "button",
            "pension_funds",
            'hx-get="/pensions/type/new/"',
            "Pridėti II pakopos fondą",
        ),
    ]


def _saving_data(saving_once):
    return {
        "date": "1999-01-01",
        "price": "1",
        "fee": "0",
        "account": saving_once().account.pk,
        "saving_type": saving_once().saving_type.pk,
    }


SAVES = [
    pytest.param(lambda saving_once: reverse("savings:new"), _saving_data, id="new"),
    pytest.param(
        lambda saving_once: reverse("savings:update", kwargs={"pk": saving_once().pk}),
        _saving_data,
        id="update",
    ),
]
DELETE = pytest.param(
    lambda saving_once: reverse("savings:delete", kwargs={"pk": saving_once().pk}),
    lambda saving_once: {},
    id="delete",
)


def _fund_data(saving_once):
    return {"title": "TTT", "type": "funds", "fee_source": "investment"}


FUND_FORMS = [
    pytest.param(
        lambda saving_once: reverse("savings:type_new"), _fund_data, id="fund_new"
    ),
    pytest.param(
        lambda saving_once: reverse(
            "savings:type_update", kwargs={"pk": saving_once().saving_type.pk}
        ),
        _fund_data,
        id="fund_update",
    ),
]


def _pension_data(saving_once):
    return {"date": "1999-01-01", "price": "1", "pension_type": PensionTypeFactory().pk}


def _pension_fund_data(saving_once):
    return {"title": "TTT"}


PENSION_SAVES = [
    pytest.param(
        lambda saving_once: reverse("pensions:new"), _pension_data, id="pension_new"
    ),
    pytest.param(
        lambda saving_once: reverse(
            "pensions:update", kwargs={"pk": PensionFactory().pk}
        ),
        _pension_data,
        id="pension_update",
    ),
]
PENSION_FORMS = [
    *PENSION_SAVES,
    pytest.param(
        lambda saving_once: reverse(
            "pensions:delete", kwargs={"pk": PensionFactory().pk}
        ),
        lambda saving_once: {},
        id="pension_delete",
    ),
    pytest.param(
        lambda saving_once: reverse("pensions:type_new"),
        _pension_fund_data,
        id="pension_fund_new",
    ),
    pytest.param(
        lambda saving_once: reverse(
            "pensions:type_update", kwargs={"pk": PensionTypeFactory().pk}
        ),
        _pension_fund_data,
        id="pension_fund_update",
    ),
]


@pytest.mark.parametrize(
    "url_of, data_of", [*SAVES, DELETE, *FUND_FORMS, *PENSION_FORMS]
)
def test_a_form_on_the_page_fires_reload(client_logged, url_of, data_of):
    # built on a row's first read: the pension rows and `fund_new` never read it
    saving_once = cache(SavingFactory)

    response = client_logged.post(
        url_of(saving_once), data_of(saving_once), headers={"HX-Request": "true"}
    )

    assert json.loads(response.headers.get("HX-Trigger", "null")) == {"reload": {}}


def _landing(saves, tab_url):
    return [pytest.param(*save.values, tab_url, id=save.id) for save in saves]


# a delete answers 204 either way
@pytest.mark.parametrize(
    "url_of, data_of, tab_url",
    [*_landing(SAVES, "/savings/"), *_landing(PENSION_SAVES, TAB_PENSIONS)],
)
def test_a_saving_or_pension_save_without_htmx_lands_on_its_tab(
    client_logged, url_of, data_of, tab_url
):
    # built on a row's first read: the pension rows never read it
    saving_once = cache(SavingFactory)

    response = client_logged.post(url_of(saving_once), data_of(saving_once))

    assert response.url == tab_url
