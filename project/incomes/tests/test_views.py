import re
from datetime import date

import pytest
import time_machine
from django.urls import reverse, reverse_lazy

from ...accounts.tests.factories import AccountFactory
from ...bookkeeping.tests.helper import quiet_syncs
from ...core.lib.money_cells import NOTHING
from ...core.tests.utils import (
    EMPTY_FIGURE,
    FIGURE_STATE,
    FILLED_FIGURE,
    NOTHING_FOUND,
    OPTIONS,
    PAGE_TITLE,
    PAPER_PARTS,
    PAPER_TABLE_HOOKS,
    PICK,
    SEARCH_FORM,
    acts_both_ways,
    both_ways,
    chart_data,
    count_queries,
    delete_question,
    divider,
    edit_row_opening,
    element,
    field_value,
    flat_figure_cells,
    form_posts_to,
    hook,
    lead_cell_forms,
    lead_link,
    lead_text,
    nav_tabs,
    page_links,
    paper_page_parts,
    quick_add_pills,
    select_year,
    stat_card_tooltips,
    stat_cards,
    table_shells,
    view_for,
)
from .. import models, views
from ..tabs import TABS
from .factories import Income, IncomeFactory, IncomeTypeFactory

pytestmark = pytest.mark.django_db


def _update_data(account, income_type, on):
    return {
        "price": "150",
        "date": on,
        "remark": "Pastaba",
        "account": account.pk,
        "income_type": income_type.pk,
    }


def _alga_from_kasa(**fields):
    return IncomeFactory(
        income_type=IncomeTypeFactory(title="Alga", type=models.IncomeType.Types.OTHER),
        account=AccountFactory(title="Kasa"),
        **fields,
    )


FORM_POSTS = re.compile(
    r'<form\b[^>]*\bid="generic-form"[^>]*\shx-post="([^"]*)"'
    r'[^>]*\sdata-hx-trigger-form="([^"]*)"'
)
REMARK = re.compile(r'<textarea[^>]*name="remark"[^>]*>\s*([^<]*)</textarea>')


def _selected(content):
    """(value, label) of each option each select of `content` marks selected."""
    return {
        name: [
            (value, label)
            for value, selected, label in OPTIONS.findall(body)
            if selected
        ]
        for name, body in re.findall(
            r'<select name="(\w+)"[^>]*>(.*?)</select>', content, re.S
        )
    }


@time_machine.travel("2000-01-01")
@pytest.mark.parametrize(
    "url_of, trigger, values, selected_of, remark",
    [
        (
            lambda i: reverse("incomes:new"),
            "reload",
            {"date": "1999-01-01"},
            # the one account is picked for a new income; its type is not
            lambda i: {
                "account": [(str(i.account.pk), "Kasa")],
                "income_type": [("", PICK)],
            },
            [""],
        ),
        (
            lambda i: reverse("incomes:update", kwargs={"pk": i.pk}),
            "",
            {"date": "1999-01-03", "price": "77.77"},
            lambda i: {
                "account": [(str(i.account.pk), "Kasa")],
                "income_type": [(str(i.income_type.pk), "Alga")],
            },
            ["Pastaba"],
        ),
        (
            lambda i: reverse("incomes:type_new"),
            "",
            {},
            lambda i: {"type": [("salary", "Atlyginimas")]},
            [],
        ),
        (
            lambda i: reverse("incomes:type_update", kwargs={"pk": i.income_type.pk}),
            "",
            {"title": "Alga"},
            lambda i: {"type": [("other", "Kita")]},
            [],
        ),
    ],
    ids=["new", "update", "type_new", "type_update"],
)
def test_income_load_form(
    client_logged, main_user, url_of, trigger, values, selected_of, remark
):
    main_user.year = 1999
    main_user.save()
    with quiet_syncs():
        income = _alga_from_kasa(date=date(1999, 1, 3), price=7777, remark="Pastaba")
    url = url_of(income)

    actual = client_logged.get(url).content.decode("utf-8")

    assert (
        FORM_POSTS.findall(actual),
        {name: field_value(actual, name) for name in values},
        _selected(actual),
        REMARK.findall(actual),
    ) == ([(url, trigger)], values, selected_of(income), remark)


@pytest.mark.parametrize(
    "name, kwargs_of, data, row",
    [
        (
            "incomes:new",
            lambda income_type: {},
            {"date": "1999-01-01", "price": "111"},
            rf"{lead_text('main__date', '1999-01-01')}\s*"
            r"<td\b[^>]*>Alga</td>\s*"
            r"<td\b[^>]*>Kasa</td>\s*"
            rf"<td\b[^>]*></td>\s*{FILLED_FIGURE}111,00</td>",
        ),
        (
            "incomes:type_new",
            lambda income_type: {},
            {"title": "TTT", "type": "salary"},
            lead_text("", "TTT"),
        ),
        (
            "incomes:type_update",
            lambda income_type: {"pk": income_type.pk},
            {"title": "TTT", "type": "other"},
            lead_text("", "TTT"),
        ),
    ],
    ids=["income", "type", "type_update"],
)
def test_save_follows_to_the_list_showing_the_row(
    client_logged, name, kwargs_of, data, row
):
    income_type = IncomeTypeFactory(title="Alga")
    # the type forms ignore the account and income type they do not ask for
    account = AccountFactory(title="Kasa")
    posted = data | {"account": account.pk, "income_type": income_type.pk}
    url = reverse(name, kwargs=kwargs_of(income_type))
    response = client_logged.post(url, posted, follow=True)

    content = flat_figure_cells(response.content.decode("utf-8"))

    assert len(re.findall(row, content)) == 1


@pytest.mark.parametrize(
    "request_of",
    [
        lambda c, i: c.get(reverse("incomes:update", kwargs={"pk": i.pk})),
        lambda c, i: c.get(reverse("incomes:delete", kwargs={"pk": i.pk})),
        lambda c, i: c.get(
            reverse("incomes:type_update", kwargs={"pk": i.income_type.pk})
        ),
    ],
    ids=["update", "delete_form", "type_update"],
)
def test_another_journals_row_is_not_found(client_logged, second_user, request_of):
    j = second_user.journal
    income = IncomeFactory(
        income_type=IncomeTypeFactory(title="yyy", journal=j),
        account=AccountFactory(journal=j, title="a"),
    )

    response = request_of(client_logged, income)

    assert (response.status_code, Income.objects.filter(pk=income.pk).exists()) == (
        404,
        True,
    )


@pytest.mark.parametrize(
    "url_of, data, trigger, stored, expected_of",
    [
        (
            lambda i: reverse("incomes:new"),
            {"date": "1999-01-01", "price": "111"},
            [],
            lambda i: models.Income.objects.exclude(pk=i.pk).values_list(
                "date", "price", "account", "income_type"
            ),
            lambda i: [(date(1999, 1, 1), 111 * 100, i.account.pk, i.income_type.pk)],
        ),
        (
            lambda i: reverse("incomes:update", kwargs={"pk": i.pk}),
            {"price": "150", "date": "1999-12-31"},
            ['{"reload": {}}'],
            lambda i: models.Income.objects.values_list("pk", "date", "price"),
            lambda i: [(i.pk, date(1999, 12, 31), 150 * 100)],
        ),
        (
            lambda i: reverse("incomes:type_new"),
            {"title": "TTT", "type": "other"},
            ['{"reload": {}}'],
            lambda i: models.IncomeType.objects.exclude(
                pk=i.income_type.pk
            ).values_list("title", "type"),
            lambda i: [("TTT", "other")],
        ),
        (
            lambda i: reverse("incomes:type_update", kwargs={"pk": i.income_type.pk}),
            {"title": "TTT", "type": "other"},
            ['{"reload": {}}'],
            lambda i: models.IncomeType.objects.values_list("pk", "title", "type"),
            lambda i: [(i.income_type.pk, "TTT", "other")],
        ),
    ],
    ids=["income_new", "income_update", "type_new", "type_update"],
)
def test_an_htmx_save_stores_its_row_with_its_views_trigger_if_any(
    client_logged, url_of, data, trigger, stored, expected_of
):
    with quiet_syncs():
        income = IncomeFactory()
        posted = data | {
            "account": income.account.pk,
            "income_type": income.income_type.pk,
        }
        response = client_logged.post(
            url_of(income), posted, headers={"HX-Request": "true"}
        )

    assert (
        response.status_code,
        [
            value
            for key, value in response.headers.items()
            if key.lower() == "hx-trigger"
        ],
        list(stored(income)),
    ) == (204, trigger, expected_of(income))


@pytest.mark.parametrize(
    "stored, posted, today",
    [
        (date(1999, 1, 1), "1999-12-31", "2000-03-03"),
        (date(1999, 1, 1), "2010-12-31", "2010-06-01"),
        (date(1974, 12, 12), "1997-12-12", "2000-03-03"),
    ],
    ids=["same_year", "another_year", "past_record"],
)
def test_income_update_stores_the_posted_row(client_logged, stored, posted, today):
    with quiet_syncs():
        income = _alga_from_kasa(date=stored)
        data = _update_data(
            AccountFactory(title="Bankas"), IncomeTypeFactory(title="Premija"), posted
        )
        url = reverse("incomes:update", kwargs={"pk": income.pk})

        with time_machine.travel(today):
            client_logged.post(url, data, follow=True)

    assert list(
        models.Income.objects.filter(pk=income.pk).values_list(
            "date", "price", "account__title", "income_type__title", "remark"
        )
    ) == [(date.fromisoformat(posted), 150 * 100, "Bankas", "Premija", "Pastaba")]


# a price of 0 draws the empty mark, faint
@pytest.mark.parametrize(
    "url, query, price, figure",
    [
        ("incomes:list", {}, 1000, ("", "10,00")),
        ("incomes:tab_data", {}, 1000, ("", "10,00")),
        ("incomes:search", {"search": "Alga"}, 1000, ("", "10,00")),
        ("incomes:list", {}, 0, ("empty", NOTHING)),
    ],
    ids=["incomes:list", "incomes:tab_data", "incomes:search", "zero"],
)
def test_a_listed_income_reads_its_cells_in_order(
    client_logged, url, query, price, figure
):
    _alga_from_kasa(date=date(1999, 1, 3), remark="Pastaba", price=price)

    content = flat_figure_cells(client_logged.get(reverse(url), query).content.decode())

    cell = r"<td\b[^>]*>([^<]*)</td>\s*"
    row = lead_text("main__date") + r"\s*" + cell * 3 + FIGURE_STATE
    assert (re.findall(row, content), re.findall(FIGURE_STATE, content)) == (
        [("1999-01-03", "Alga", "Kasa", "Pastaba", *figure)],
        [figure],
    )


def test_list_empty_state_names_the_selected_year(client_logged, main_user):
    main_user.year = 1999
    main_user.save()

    actual = client_logged.get(reverse("incomes:list")).content.decode("utf-8")

    assert re.findall(
        rf"<div {hook('alert')}>\s*(\d+) metais įrašų nėra\.", actual
    ) == ["1999"]


def test_view_incomes_delete_load_form(client_logged):
    p = _alga_from_kasa(date=date(1999, 1, 3))

    url = reverse("incomes:delete", kwargs={"pk": p.pk})
    response = client_logged.get(url)

    actual = response.content.decode("utf-8")

    assert form_posts_to(actual, "delete-form") == url
    assert delete_question(actual) == ["1999-01-03: Alga"]


@pytest.mark.parametrize(
    "journal, landing",
    [
        pytest.param("own", (204, False), id="own"),
        pytest.param("other", (404, True), id="other_journal"),
    ],
)
def test_a_delete_post_takes_only_its_own_journals_income(
    client_logged, main_user, second_user, journal, landing
):
    owner = {"own": main_user, "other": second_user}[journal]
    income = IncomeFactory(
        income_type=IncomeTypeFactory(title="yyy", journal=owner.journal),
        account=AccountFactory(journal=owner.journal, title="a"),
    )

    response = client_logged.post(reverse("incomes:delete", kwargs={"pk": income.pk}))

    assert (
        response.status_code,
        Income.objects.filter(pk=income.pk).exists(),
    ) == landing


@pytest.mark.parametrize(
    "search, shown",
    [
        ("xxx", NOTHING_FOUND),
        ("-y -5", NOTHING_FOUND),
        ("-y 10000", NOTHING_FOUND),
        (
            "1999 alga",
            rf"{lead_text('main__date', '1999-01-03')}\s*"
            r"<td\b[^>]*>[^<]*</td>\s*"
            r"<td\b[^>]*>[^<]*</td>\s*"
            r"<td\b[^>]*>Pastaba</td>",
        ),
    ],
    ids=["not_found", "below_the_first_year", "above_the_last_year", "found"],
)
def test_search_answers_the_matches_or_nothing_found(client_logged, search, shown):
    _alga_from_kasa(date=date(1999, 1, 3), remark="Pastaba")

    response = client_logged.get(reverse("incomes:search"), {"search": search})

    assert len(re.findall(shown, response.content.decode("utf-8"))) == 1


def _alga_rows(content):
    return len(re.findall(r"<td\b[^>]*>Alga</td>", content))


def _page_links(content):
    """(url, text, target, its icon's arrow hooks) of each page link."""
    return [
        (link["url"], link["text"], link["target"], link["icon"])
        for link in page_links(content)
    ]


# 51 matches: a page holds 50
@pytest.mark.parametrize(
    "query, read, expected",
    [
        pytest.param({"search": "1999 alga"}, _alga_rows, 50, id="first_page"),
        pytest.param({"page": 2, "search": "alga"}, _alga_rows, 1, id="second_page"),
        pytest.param(
            {"search": "alga"},
            _page_links,
            [
                ("/incomes/search/?page=2&search=alga", "2", "#data", ()),
                (
                    "/incomes/search/?page=2&search=alga",
                    "",
                    "#data",
                    ("bi-chevron-double-right",),
                ),
            ],
            id="page_links_keep_the_search",
        ),
    ],
)
def test_search_pagination(client_logged, query, read, expected):
    a = AccountFactory()
    t = IncomeTypeFactory(title="Alga")
    i = IncomeFactory.build_batch(51, account=a, income_type=t, date=date(1999, 1, 3))
    Income.objects.bulk_create(i)

    url = reverse("incomes:search")
    actual = client_logged.get(url, query).content.decode("utf-8")

    assert read(actual) == expected


@pytest.mark.parametrize(
    "url, query, dates, rows",
    [
        (
            "incomes:search",
            {"search": "type"},
            ["2000-01-15", "1999-01-15"],
            [("", "2000-01-15"), ("table-group-divider", "1999-01-15")],
        ),
        (
            "incomes:list",
            {},
            ["1999-01-15", "1999-02-15", "1999-02-20"],
            [
                ("", "1999-02-20"),
                ("", "1999-02-15"),
                ("table-group-divider", "1999-01-15"),
            ],
        ),
    ],
    ids=["search_two_januaries", "year_list_two_months"],
)
def test_a_divider_opens_each_new_month(client_logged, url, query, dates, rows):
    for on in dates:
        IncomeFactory(date=date.fromisoformat(on), income_type__title="Income Type")

    content = client_logged.get(reverse(url), query).content.decode("utf-8")

    found = re.findall(
        edit_row_opening()
        + r' class="([^"]*)">\s*'
        + lead_link("main__date", r"([\d-]+)"),
        content,
    )
    assert [(divider(classes), day) for classes, day in found] == rows


HTMX = {"HX-Request": "true"}


@pytest.mark.parametrize(
    "url_name, headers, whole, title",
    [
        pytest.param(
            "incomes:tab_data", {}, True, "Pajamos | Duomenys", id="visited_plainly"
        ),
        pytest.param(
            "incomes:tab_types",
            {**HTMX, "HX-History-Restore-Request": "true"},
            True,
            "Pajamos | Rūšys",
            id="history_restore",
        ),
        pytest.param(
            "incomes:tab_index", HTMX, False, "Pajamos | Apžvalga", id="index_by_htmx"
        ),
        pytest.param(
            "incomes:tab_types", HTMX, False, "Pajamos | Rūšys", id="types_by_htmx"
        ),
    ],
)
def test_a_tab_url_returns_the_whole_page_unless_htmx_swaps_it(
    client_logged, url_name, headers, whole, title
):
    content = client_logged.get(reverse(url_name), headers=headers).content.decode()

    assert _whole_page(content) == (dict.fromkeys(PAPER_PARTS, whole), whole, [title])


@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            nav_tabs,
            [
                ("index", "/incomes/index/", "Apžvalga"),
                ("data", "/incomes/data/", "Duomenys"),
                ("types", "/incomes/types/", "Rūšys"),
            ],
            id="nav_offers_every_tab",
        ),
        pytest.param(
            lambda content: re.findall(
                rf"<h2 {hook('panel__title')}>([^<]*)<", content
            ),
            ["Pajamos per mėnesį"],
            id="panels_titled",
        ),
        pytest.param(
            quick_add_pills,
            [
                (
                    "button",
                    "types",
                    'hx-get="/incomes/type/new/"',
                    "Pridėti pajamų rūšį",
                ),
                ("button", "", 'hx-get="/incomes/new/"', "Pridėti pajamas"),
            ],
            id="quick_add_offers_its_pills",
        ),
    ],
)
def test_the_overview_page_draws(client_logged, read, expected):
    content = client_logged.get(reverse("incomes:index")).content.decode()

    assert read(content) == expected


def _types_tab_of_alga_and_kita(client):
    alga = IncomeTypeFactory(title="Alga")
    IncomeTypeFactory(title="Kita")
    IncomeFactory(date=date(1999, 2, 5), price=90_000, income_type=alga)
    IncomeFactory(date=date(1998, 2, 5), price=70_000, income_type=alga)

    return flat_figure_cells(client.get(reverse("incomes:tab_types")).content.decode())


@time_machine.travel("1999-09-15")
@pytest.mark.parametrize(
    "row",
    [
        (
            rf"{lead_text('', 'Alga')}\s*{FILLED_FIGURE}900</td>\s*"
            rf"{FILLED_FIGURE}700</td>\s*{FILLED_FIGURE}100%</td>\s*"
            r'<td data-cell="">1999-02-05</td>\s*</tr>'
        ),
        (
            rf"{lead_text('', 'Kita')}\s*{EMPTY_FIGURE}{NOTHING}</td>\s*"
            rf"{EMPTY_FIGURE}{NOTHING}</td>\s*{EMPTY_FIGURE}{NOTHING}</td>\s*"
            rf'<td data-cell="empty">{NOTHING}</td>\s*</tr>'
        ),
        (
            rf"<tr {hook('main__total')}>\s*<td>Viso</td>\s*"
            rf"{FILLED_FIGURE}900</td>\s*{FILLED_FIGURE}700</td>\s*"
            rf"{FILLED_FIGURE}100%</td>\s*<td></td>\s*</tr>"
        ),
    ],
    ids=["with_incomes", "no_incomes", "total"],
)
def test_types_tab_states_each_type_in_a_row(client_logged, row):
    content = _types_tab_of_alga_and_kita(client_logged)

    assert len(re.findall(row, content)) == 1


# no type took any income: the Total is the empty mark
@time_machine.travel("1999-09-15")
def test_types_tab_total_of_nothing_draws_the_empty_mark(client_logged):
    IncomeTypeFactory(title="Kita")

    content = flat_figure_cells(
        client_logged.get(reverse("incomes:tab_types")).content.decode()
    )
    foot = re.search(r"<tfoot>(.*?)</tfoot>", content, re.S)[1]

    assert re.findall(FIGURE_STATE, foot) == [("empty", NOTHING)] * 3


@time_machine.travel("2000-09-15")
def test_types_tab_of_a_past_year_shows_its_own_last_income(main_user, client_logged):
    main_user.year = 1999
    main_user.save()
    alga = IncomeTypeFactory(title="Alga")
    IncomeFactory(date=date(1999, 5, 5), income_type=alga)
    IncomeFactory(date=date(2000, 2, 2), income_type=alga)

    content = client_logged.get(reverse("incomes:tab_types")).content.decode()

    assert re.findall(r'<td data-cell="">(\d{4}-\d\d-\d\d)</td>', content) == [
        "1999-05-05"
    ]


@time_machine.travel("1999-09-15")
@pytest.mark.parametrize(
    "query, titles",
    [
        pytest.param({}, ["Alga", "Zeta", "Viso"], id="by_title"),
        pytest.param({"order": "share"}, ["Zeta", "Alga", "Viso"], id="by_share"),
    ],
)
def test_types_tab_sorts_by_the_asked_column(client_logged, query, titles):
    alga = IncomeTypeFactory(title="Alga")
    zeta = IncomeTypeFactory(title="Zeta")
    IncomeFactory(date=date(1999, 2, 5), price=10_000, income_type=alga)
    IncomeFactory(date=date(1999, 2, 5), price=90_000, income_type=zeta)

    content = client_logged.get(reverse("incomes:tab_types"), query).content.decode()

    # in the page's order: each type's title in its Lead cell, the Total's plain one
    rows = re.findall(
        rf"<tr[^>]*>\s*{lead_link('')}"
        rf"|<tr {hook('main__total')}>\s*<td>([^<]*)</td>",
        content,
    )
    assert ["".join(row) for row in rows] == titles


def test_types_tab_draws_no_group_dividers(client_logged):
    IncomeTypeFactory(title="Alga", type="salary")
    IncomeTypeFactory(title="Kita", type="other")

    content = client_logged.get(reverse("incomes:tab_types")).content.decode()

    rows = re.findall(
        edit_row_opening() + r'(?: class="([^"]*)")?>\s*' + lead_link("", r"(\w+)"),
        content,
    )
    assert [(divider(classes), title) for classes, title in rows] == [
        ("", "Alga"),
        ("", "Kita"),
    ]


def _overview_of_alga(client):
    alga = IncomeTypeFactory(title="Alga")
    IncomeFactory(date=date(1999, 1, 5), price=90_000, income_type=alga)
    IncomeFactory(date=date(1998, 1, 5), price=80_000, income_type=alga)
    IncomeFactory(date=date(1998, 12, 5), price=5_000, income_type=alga)

    return client.get(reverse("incomes:tab_index")).content.decode()


@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            stat_cards,
            [
                ("Šiais metais", "900", "Pernai 800"),
                ("Per mėnesį", "100", "9 mėnesiai"),
                ("Didžiausia rūšis", "Alga", "100% metų sumos"),
            ],
            id="figures",
        ),
        pytest.param(
            stat_card_tooltips,
            [
                "Metų suma, padalinta iš prabėgusių mėnesių",
                "Didžiausią šių metų dalį sudaranti pajamų rūšis",
            ],
            id="explanations",
        ),
    ],
)
@time_machine.travel("1999-09-15")
def test_overview_states_the_year_in_three_cards(client_logged, read, expected):
    content = _overview_of_alga(client_logged)

    assert read(content) == expected


@time_machine.travel("1999-09-15")
def test_overview_charts_the_year_against_last_year_to_the_same_day(client_logged):
    IncomeFactory(date=date(1999, 2, 5), price=90_000)
    IncomeFactory(date=date(1998, 9, 10), price=80_000)
    IncomeFactory(date=date(1998, 9, 20), price=5_000)

    content = client_logged.get(reverse("incomes:tab_index")).content.decode()
    chart = chart_data(content, "months")
    data = {series["name"]: series["data"] for series in chart["series"]}

    assert (data["1999"], data["1998"]) == (
        [0.0, 900.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 800.0],
    )


def _tab_queries(client, tab):
    return count_queries(lambda: client.get(tab.url, headers={"HX-Request": "true"}))


@pytest.mark.parametrize("tab", TABS, ids=lambda tab: tab.name)
def test_tab_query_count_does_not_grow_with_the_incomes(client_logged, tab):
    with quiet_syncs():
        for i in range(2):
            IncomeFactory(income_type=IncomeTypeFactory(title=f"T{i}"))
    two = _tab_queries(client_logged, tab)

    with quiet_syncs():
        for i in range(2, 6):
            IncomeFactory(income_type=IncomeTypeFactory(title=f"T{i}"))
    six = _tab_queries(client_logged, tab)

    assert six == two


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            lambda rf, u: view_for(rf, u, views.TabIndex).get_context_data(),
            id="tab_index",
        ),
        pytest.param(
            lambda rf, u: view_for(rf, u, views.Lists).get_queryset(), id="list"
        ),
        pytest.param(
            lambda rf, u: view_for(rf, u, views.TabTypes).get_context_data(),
            id="tab_types",
        ),
    ],
)
def test_a_user_with_no_year_raises(rf, main_user, call):
    main_user.year = None

    with pytest.raises(ValueError, match="has no year"):
        call(rf, main_user)


def _column_heads(content):
    """(label, whether it reads left) of each column head."""
    return [
        (
            label,
            "text-left" in " ".join(re.findall(r'\bclass="([^"]*)"', attrs)).split(),
        )
        for attrs, label in re.findall(r"<th\b([^>]*)>([^<]*)</th>", content)
    ]


SUBNAV = re.compile(element("nav", "subnav"))
RELOAD_LISTENERS = re.compile(
    r'<div hx-get="([^"]*)" hx-target="([^"]*)" hx-trigger="([^"]*)"'
)
WHOLE_TABLE_SHELL = [(PAPER_TABLE_HOOKS, "")]
# an Income row's double click and its Lead cell's acts; a type's, its edit alone
INCOME_ACTS = lead_cell_forms("incomes:update", "incomes:delete")
TYPE_ACTS = lead_cell_forms("incomes:type_update")


def _head_row_and_foot_cells(content):
    """How many cells the table's head, its first row and its Total row draw."""
    head = re.search(r"<thead\b.*?</thead>", content, re.S)[0]
    row = re.search(r"<tbody\b.*?</tr>", content, re.S)[0]
    foot = re.search(r"<tfoot\b.*?</tfoot>", content, re.S)[0]
    return {
        "head": len(re.findall(r"<th\b", head)),
        "row": len(re.findall(r"<td\b", row)),
        "foot": len(re.findall(r"<td\b", foot)),
    }


def _income_of_1999():
    return IncomeFactory(date=date(1999, 1, 1))


def _whole_page(content):
    return (
        paper_page_parts(content),
        bool(re.search(element("div", "paper-skin"), content)),
        PAGE_TITLE.findall(content),
    )


@pytest.mark.parametrize(
    "url, headers, factory, read, expected_of",
    [
        pytest.param(
            reverse_lazy("incomes:list"),
            {},
            _income_of_1999,
            acts_both_ways,
            lambda drawn: both_ways(INCOME_ACTS(drawn.pk)),
            id="list_row_date_and_bin_open_its_own_forms",
        ),
        pytest.param(
            reverse_lazy("incomes:tab_types"),
            {},
            IncomeTypeFactory,
            acts_both_ways,
            lambda drawn: both_ways(TYPE_ACTS(drawn.pk)),
            id="types_row_first_cell_opens_its_edit_form",
        ),
        pytest.param(
            reverse_lazy("incomes:tab_types"),
            {},
            IncomeTypeFactory,
            _head_row_and_foot_cells,
            lambda drawn: {"head": 5, "row": 5, "foot": 5},
            id="types_table_draws_only_its_five_columns",
        ),
        pytest.param(
            reverse_lazy("incomes:list"),
            {},
            _income_of_1999,
            _column_heads,
            lambda drawn: [
                ("Data", True),
                ("Pajamų rūšis", True),
                ("Sąskaita", True),
                ("Pastaba", True),
                ("Suma", False),
                ("", False),
            ],
            id="list_heads_its_text_columns_left",
        ),
        pytest.param(
            reverse_lazy("incomes:list"),
            {},
            _income_of_1999,
            table_shells(*PAPER_TABLE_HOOKS),
            lambda drawn: WHOLE_TABLE_SHELL,
            id="list_table_shell",
        ),
        pytest.param(
            reverse_lazy("incomes:tab_types"),
            {},
            IncomeTypeFactory,
            table_shells(*PAPER_TABLE_HOOKS),
            lambda drawn: WHOLE_TABLE_SHELL,
            id="types_table_shell",
        ),
        pytest.param(
            reverse_lazy("incomes:list"),
            {},
            _income_of_1999,
            SUBNAV.findall,
            lambda drawn: [],
            id="list_draws_no_subnav",
        ),
        pytest.param(
            reverse_lazy("incomes:tab_data"),
            {},
            _income_of_1999,
            SEARCH_FORM.findall,
            lambda drawn: [("/incomes/search/", "#data", "search")],
            id="tab_data_searches_from_its_form",
        ),
        # only the open tab reloads on a saved income, drawn once on a whole page
        *[
            pytest.param(
                reverse_lazy("incomes:tab_data"),
                headers,
                _income_of_1999,
                RELOAD_LISTENERS.findall,
                lambda drawn: [("/incomes/data/", "#tab_content", "reload from:body")],
                id=f"tab_data_reloads_alone_{name}",
            )
            for name, headers in [("fragment", HTMX), ("page", {})]
        ],
    ],
)
def test_an_incomes_response_draws(
    client_logged, main_user, url, headers, factory, read, expected_of
):
    select_year(main_user, 1999)
    drawn = factory()

    content = client_logged.get(url, headers=headers).content.decode("utf-8")

    assert read(content) == expected_of(drawn)
