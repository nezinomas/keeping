import json
import re
from datetime import date

import pytest
import time_machine
from django.urls import reverse

from ...accounts.tests.factories import AccountFactory
from ...bookkeeping.tests.helper import quiet_syncs
from ...core.tests.utils import (
    count_queries,
    edit_row_opening,
    element,
    field_errors,
    hook,
    hooks_of,
    quick_add_pills,
    row_forms,
    row_start,
    stat_card_tooltips,
    stat_cards,
    view_for,
)
from .. import models, views
from ..tabs import TABS
from .factories import Income, IncomeFactory, IncomeTypeFactory

pytestmark = pytest.mark.django_db

DATE_CELL = rf"<td {hook('main__date')}>"
FIGURE_CELL = rf"<td {hook('main__figure')}>"


def _update_data(income, on="1999-12-31"):
    return {
        "price": "150",
        "date": on,
        "remark": "Pastaba",
        "account": income.account.pk,
        "income_type": income.income_type.pk,
    }


def _alga_from_kasa(**fields):
    return IncomeFactory(
        income_type=IncomeTypeFactory(title="Alga"),
        account=AccountFactory(title="Kasa"),
        **fields,
    )


@time_machine.travel("2000-01-01")
@pytest.mark.parametrize(
    "url_of, trigger, expected_of",
    [
        (
            lambda i: reverse("incomes:new"),
            "reload",
            lambda i: ['<input type="text" name="date" value="1999-01-01"'],
        ),
        (
            lambda i: reverse("incomes:update", kwargs={"pk": i.pk}),
            "",
            lambda i: [
                '<input type="text" name="date" value="1999-01-03"',
                '<input type="text" name="price" value="77.77"',
                f'<option value="{i.account.pk}" selected>Kasa</option>',
                f'<option value="{i.income_type.pk}" selected>Alga</option>',
                "Pastaba</textarea>",
            ],
        ),
        (lambda i: reverse("incomes:type_new"), "", lambda i: []),
        (
            lambda i: reverse("incomes:type_update", kwargs={"pk": i.income_type.pk}),
            "",
            lambda i: [],
        ),
    ],
    ids=["new", "update", "type_new", "type_update"],
)
def test_income_load_form(client_logged, main_user, url_of, trigger, expected_of):
    main_user.year = 1999
    main_user.save()
    with quiet_syncs():
        income = _alga_from_kasa(date=date(1999, 1, 3), price=7777, remark="Pastaba")
    url = url_of(income)

    actual = client_logged.get(url).content.decode("utf-8")

    assert re.search(
        rf'id="generic-form"[^>]*hx-post="{url}"[^>]*data-hx-trigger-form="{trigger}"',
        actual,
    )
    assert [text for text in expected_of(income) if text not in actual] == []


@pytest.mark.parametrize(
    "name, data, row",
    [
        (
            "incomes:new",
            {"date": "1999-01-01", "price": "111"},
            rf"{DATE_CELL}1999-01-01</td>\s*"
            r"<td\b[^>]*>Alga</td>\s*"
            r"<td\b[^>]*>Kasa</td>\s*"
            rf"<td\b[^>]*></td>\s*{FIGURE_CELL}111,00</td>",
        ),
        (
            "incomes:type_new",
            {"title": "TTT", "type": "salary"},
            r"<td>TTT</td>",
        ),
        (
            "incomes:type_update",
            {"title": "TTT", "type": "other"},
            r"<td>TTT</td>",
        ),
    ],
    ids=["income", "type", "type_update"],
)
def test_save_follows_to_the_list_showing_the_row(client_logged, name, data, row):
    income_type = IncomeTypeFactory(title="Alga")
    # the type forms ignore the account and income type they do not ask for
    account = AccountFactory(title="Kasa")
    posted = data | {"account": account.pk, "income_type": income_type.pk}
    kwargs = {"pk": income_type.pk} if name == "incomes:type_update" else {}

    response = client_logged.post(reverse(name, kwargs=kwargs), posted, follow=True)

    assert re.search(row, response.content.decode("utf-8"))


def test_income_save_by_htmx_stores_the_row_quietly(client_logged):
    a = AccountFactory()
    i = IncomeTypeFactory()

    data = {"date": "1999-01-01", "price": "111", "account": a.pk, "income_type": i.pk}

    url = reverse("incomes:new")

    response = client_logged.post(url, data, **{"HTTP_HX-Request": "true"})

    stored = models.Income.objects.values_list(
        "date", "price", "account", "income_type"
    )
    assert (response.status_code, "HX-Trigger" in response.headers, list(stored)) == (
        204,
        False,
        [(date(1999, 1, 1), 111 * 100, a.pk, i.pk)],
    )


@pytest.mark.parametrize(
    "name, data, model, errors",
    [
        (
            "incomes:new",
            {"date": "x", "price": "x", "account": "x", "income_type": "x"},
            models.Income,
            [
                ("date", "Įveskite tinkamą datą."),
                (
                    "account",
                    "Pasirinkite tinkamą reikšmę. Parinkta reikšmė nėra galima.",
                ),
                (
                    "income_type",
                    "Pasirinkite tinkamą reikšmę. Parinkta reikšmė nėra galima.",
                ),
                ("price", "Įveskite skaičių."),
            ],
        ),
        (
            "incomes:type_new",
            {"title": ""},
            models.IncomeType,
            [
                ("title", "Šis laukas yra privalomas."),
                ("type", "Šis laukas yra privalomas."),
            ],
        ),
    ],
    ids=["income", "type"],
)
def test_invalid_data_is_refused_with_its_errors(
    client_logged, name, data, model, errors
):
    response = client_logged.post(reverse(name), data)

    assert (field_errors(response.content.decode()), model.objects.count()) == (
        errors,
        0,
    )


@pytest.mark.parametrize(
    "request_of",
    [
        lambda c, i: c.get(reverse("incomes:update", kwargs={"pk": i.pk})),
        lambda c, i: c.get(reverse("incomes:delete", kwargs={"pk": i.pk})),
        lambda c, i: c.post(reverse("incomes:delete", kwargs={"pk": i.pk})),
        lambda c, i: c.get(
            reverse("incomes:type_update", kwargs={"pk": i.income_type.pk})
        ),
    ],
    ids=["update", "delete_form", "delete", "type_update"],
)
def test_another_journals_row_is_not_found(client_logged, second_user, request_of):
    j = second_user.journal
    income = IncomeFactory(
        income_type=IncomeTypeFactory(title="yyy", journal=j),
        account=AccountFactory(journal=j, title="a"),
    )

    response = request_of(client_logged, income)

    assert response.status_code == 404
    assert Income.objects.filter(pk=income.pk).exists()


@pytest.mark.parametrize(
    "url_of, data",
    [
        (
            lambda i: reverse("incomes:update", kwargs={"pk": i.pk}),
            {"price": "150", "date": "1999-12-31"},
        ),
        (lambda i: reverse("incomes:type_new"), {"title": "TTT", "type": "salary"}),
    ],
    ids=["income_update", "type_new"],
)
def test_a_save_by_htmx_triggers_reload(client_logged, url_of, data):
    with quiet_syncs():
        income = IncomeFactory()
        posted = data | {
            "account": income.account.pk,
            "income_type": income.income_type.pk,
        }
        response = client_logged.post(
            url_of(income), posted, headers={"HX-Request": "true"}
        )

    assert response.status_code == 204
    assert response.headers.get("HX-Trigger", "") == '{"reload": {}}'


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
        url = reverse("incomes:update", kwargs={"pk": income.pk})

        with time_machine.travel(today):
            client_logged.post(url, _update_data(income, posted), follow=True)

    actual = models.Income.objects.get(pk=income.pk)
    assert actual.date == date.fromisoformat(posted)
    assert actual.price == 150 * 100
    assert actual.account.title == "Kasa"
    assert actual.income_type.title == "Alga"
    assert actual.remark == "Pastaba"


def test_incomes_data_search_form(client_logged):
    url = reverse("incomes:tab_data")
    response = client_logged.get(url).content.decode("utf-8")

    search = reverse("incomes:search")
    assert re.search(
        rf'id="search-form"\s+hx-get="{search}"[^>]*>\s*'
        r'<input type="search" name="search"',
        response,
    )


@pytest.mark.parametrize(
    "url, has_subnav",
    [("incomes:list", False), ("incomes:tab_data", True)],
    ids=["list", "tab_data"],
)
def test_incomes_list_shows_the_price_with_the_subnav_only_on_the_tab(
    client_logged, url, has_subnav
):
    IncomeFactory(price=1000)

    content = client_logged.get(reverse(url)).content.decode()

    assert (
        re.findall(rf"{FIGURE_CELL}([^<]*)</td>", content),
        bool(re.search(rf"<nav {hook('subnav')}>", content)),
    ) == (["10,00"], has_subnav)


def test_the_list_heads_its_text_columns_left(client_logged):
    IncomeFactory()

    content = client_logged.get(reverse("incomes:list")).content.decode("utf-8")

    headers = re.findall(r'<th class="([^"]*)">([^<]*)</th>', content)
    left = [label for classes, label in headers if "text-left" in classes.split()]
    assert left == ["Data", "Pajamų rūšis", "Sąskaita", "Pastaba"]


def test_list_empty_state_names_the_selected_year(client_logged, main_user):
    main_user.year = 1999
    main_user.save()

    actual = client_logged.get(reverse("incomes:list")).content.decode("utf-8")

    assert re.search(rf"<div {hook('alert')}>\s*1999 metais įrašų nėra\.", actual)


@pytest.mark.parametrize(
    "url, query",
    [("incomes:list", {}), ("incomes:search", {"search": "Alga"})],
    ids=["list", "search"],
)
def test_list_and_search_render_the_same_type_and_account_cells(
    client_logged, url, query
):
    _alga_from_kasa()

    content = client_logged.get(reverse(url), query).content.decode()

    assert re.search(r"<td\b[^>]*>Alga</td>\s*<td\b[^>]*>Kasa</td>", content)


def test_view_incomes_delete_load_form(client_logged):
    p = _alga_from_kasa(date=date(1999, 1, 3))

    url = reverse("incomes:delete", kwargs={"pk": p.pk})
    response = client_logged.get(url)

    actual = response.content.decode("utf-8")

    assert re.search(
        rf'<form method="POST" id="delete-form"[^>]*hx-post="{url}"', actual
    )
    assert "Ar tikrai norite ištrinti: <strong>1999-01-03: Alga</strong>?" in actual


def test_view_incomes_delete(client_logged):
    p = IncomeFactory()

    url = reverse("incomes:delete", kwargs={"pk": p.pk})

    response = client_logged.post(url, {}, follow=True)

    assert response.status_code == 204

    assert models.Income.objects.all().count() == 0


@pytest.mark.parametrize(
    "search, shown",
    [
        ("xxx", rf"<div {hook('alert')}>\s*Nieko nerasta\s*</div>"),
        (
            "1999 alga",
            rf"{DATE_CELL}1999-01-03</td>\s*"
            r"<td\b[^>]*>[^<]*</td>\s*"
            r"<td\b[^>]*>[^<]*</td>\s*"
            r"<td\b[^>]*>Pastaba</td>",
        ),
    ],
    ids=["not_found", "found"],
)
def test_search_answers_the_matches_or_nothing_found(client_logged, search, shown):
    _alga_from_kasa(date=date(1999, 1, 3), remark="Pastaba")

    response = client_logged.get(reverse("incomes:search"), {"search": search})

    assert re.search(shown, response.content.decode("utf-8"))


@pytest.mark.parametrize(
    "query, expected",
    [({"search": "1999 alga"}, 50), ({"page": 2, "search": "alga"}, 1)],
    ids=["first_page", "second_page"],
)
def test_search_pagination(client_logged, query, expected):
    a = AccountFactory()
    t = IncomeTypeFactory(title="Alga")
    i = IncomeFactory.build_batch(51, account=a, income_type=t)
    Income.objects.bulk_create(i)

    url = reverse("incomes:search")
    response = client_logged.get(url, query)
    actual = response.content.decode("utf-8")

    assert len(re.findall(r"<td\b[^>]*>Alga</td>", actual)) == expected


def test_search_page_links_keep_the_search(client_logged):
    a = AccountFactory()
    t = IncomeTypeFactory(title="Alga")
    Income.objects.bulk_create(IncomeFactory.build_batch(51, account=a, income_type=t))

    url = reverse("incomes:search")
    content = client_logged.get(url, {"search": "alga"}).content.decode("utf-8")

    # the other page's number and the next arrow
    page_link = (
        r'<a role="button"[^>]*hx-get="/incomes/search/\?page=2&search=alga"'
        r'[^>]* hx-target="#data"'
    )
    assert len(re.findall(page_link, content)) == 2


def test_an_income_row_opens_its_own_forms(client_logged):
    income = IncomeFactory()

    actual = client_logged.get(reverse("incomes:list")).content.decode("utf-8")

    update = f"/incomes/update/{income.pk}/"
    assert row_forms(actual) == [
        (
            update,
            [("edit-col", update), ("delete-col", f"/incomes/delete/{income.pk}/")],
        )
    ]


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
        row_start() + rf' class="([^"]*)">\s*{DATE_CELL}([\d-]+)</td>', content
    )
    assert [
        (" ".join(hooks_of(classes, "table-group-divider")), day)
        for classes, day in found
    ] == rows


@pytest.mark.parametrize(
    "url_name, headers",
    [
        pytest.param("incomes:tab_data", {}, id="visited_plainly"),
        pytest.param(
            "incomes:tab_types",
            {"HX-Request": "true", "HX-History-Restore-Request": "true"},
            id="history_restore",
        ),
    ],
)
def test_a_tab_url_returns_the_whole_page(client_logged, url_name, headers):
    content = client_logged.get(reverse(url_name), headers=headers).content.decode()

    assert (
        bool(re.search(rf"<nav {hook('subnav')}>", content)),
        '<link rel="stylesheet" href="/static/css/paper.min.css">' in content,
        bool(re.search(hook("paper-skin"), content)),
    ) == (True, True, True)


@pytest.mark.parametrize(
    "url_name, title",
    [
        pytest.param("incomes:tab_index", "Pajamos | Apžvalga", id="index"),
        pytest.param("incomes:tab_types", "Pajamos | Rūšys", id="types"),
    ],
)
def test_a_tab_url_requested_by_htmx_returns_the_fragment_alone(
    client_logged, url_name, title
):
    content = client_logged.get(
        reverse(url_name), headers={"HX-Request": "true"}
    ).content.decode()

    assert (
        re.findall(r"<title>([^<]*)</title>", content),
        bool(re.search(rf"<nav {hook('subnav')}>", content)),
        bool(re.search(element("div", "quick-add"), content)),
    ) == ([title], False, False)


@pytest.mark.parametrize(
    "headers", [{"HX-Request": "true"}, {}], ids=["fragment", "page"]
)
def test_only_the_open_tab_reloads_on_a_saved_income(client_logged, headers):
    content = client_logged.get(
        reverse("incomes:tab_data"), headers=headers
    ).content.decode()

    listeners = re.findall(
        r'<div hx-get="([^"]*)" hx-target="([^"]*)" hx-trigger="([^"]*)"', content
    )
    assert listeners == [("/incomes/data/", "#tab_content", "reload from:body")]


def test_nav_offers_every_tab(client_logged):
    content = client_logged.get(reverse("incomes:index")).content.decode()

    assert re.findall(
        r'<button\s+id="tab-(\w+)"[^>]*hx-get="([^"]*)"[^>]*>\s*([^<]*?)\s*</button>',
        content,
    ) == [
        ("index", "/incomes/index/", "Apžvalga"),
        ("data", "/incomes/data/", "Duomenys"),
        ("types", "/incomes/types/", "Rūšys"),
    ]


@pytest.mark.parametrize(
    "url_name, heading",
    [
        pytest.param(
            "incomes:tab_types", "<title>Pajamos | Rūšys</title>", id="browser_title"
        ),
        pytest.param(
            "incomes:tab_index",
            rf"<h2 {hook('panel__title')}>Pajamos per mėnesį</h2>",
            id="months_panel_title",
        ),
    ],
)
def test_tab_states_its_title(client_logged, url_name, heading):
    content = client_logged.get(reverse(url_name)).content.decode()

    assert re.search(heading, content)


def _types_tab_of_alga_and_kita(client):
    alga = IncomeTypeFactory(title="Alga")
    IncomeTypeFactory(title="Kita")
    IncomeFactory(date=date(1999, 2, 5), price=90_000, income_type=alga)
    IncomeFactory(date=date(1998, 2, 5), price=70_000, income_type=alga)

    return client.get(reverse("incomes:tab_types")).content.decode()


@time_machine.travel("1999-09-15")
@pytest.mark.parametrize(
    "row",
    [
        (
            rf"<td>Alga</td>\s*{FIGURE_CELL}900</td>\s*"
            rf"{FIGURE_CELL}700</td>\s*{FIGURE_CELL}100%</td>\s*"
            r"<td>1999-02-05</td>"
        ),
        (
            rf"<td>Kita</td>\s*{FIGURE_CELL}–</td>\s*"
            rf"{FIGURE_CELL}–</td>\s*{FIGURE_CELL}–</td>\s*"
            r"<td>–</td>"
        ),
        (
            rf"<tr {hook('main__total')}>\s*<td>Viso</td>\s*"
            rf"{FIGURE_CELL}900</td>\s*{FIGURE_CELL}700</td>\s*"
            rf"{FIGURE_CELL}100%</td>"
        ),
    ],
    ids=["with_incomes", "no_incomes", "total"],
)
def test_types_tab_states_each_type_in_a_row(client_logged, row):
    content = _types_tab_of_alga_and_kita(client_logged)

    assert re.search(row, content)


@time_machine.travel("2000-09-15")
def test_types_tab_of_a_past_year_shows_its_own_last_income(main_user, client_logged):
    main_user.year = 1999
    main_user.save()
    alga = IncomeTypeFactory(title="Alga")
    IncomeFactory(date=date(1999, 5, 5), income_type=alga)
    IncomeFactory(date=date(2000, 2, 2), income_type=alga)

    content = client_logged.get(reverse("incomes:tab_types")).content.decode()

    assert "<td>1999-05-05</td>" in content
    assert "<td>2000-02-02</td>" not in content


def test_types_tab_edits_each_type_from_its_row(client_logged):
    alga = IncomeTypeFactory(title="Alga")
    link = reverse("incomes:type_update", kwargs={"pk": alga.pk})

    content = client_logged.get(reverse("incomes:tab_types")).content.decode()

    assert edit_row_opening(link) in content
    assert re.search(rf'hx-get="{link}" hx-target="#mainModal" {hook("edit")}', content)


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

    assert re.findall(r"<tr[^>]*>\s*<td>([^<]*)</td>", content) == titles


def _types_tab_of_two_kinds(client):
    IncomeTypeFactory(title="Alga", type="salary")
    IncomeTypeFactory(title="Kita", type="other")

    return client.get(reverse("incomes:tab_types")).content.decode()


def _type_rows(content):
    """(the row's attributes after its htmx ones, the type's title) of each row."""
    return re.findall(
        row_start() + r"([^>]*)>\s*<td>(\w+)</td>",
        content,
    )


def test_types_tab_draws_no_group_dividers(client_logged):
    content = _types_tab_of_two_kinds(client_logged)

    assert _type_rows(content) == [("", "Alga"), ("", "Kita")]


@time_machine.travel("1999-09-15")
def test_overview_states_the_year_in_three_cards(client_logged):
    alga = IncomeTypeFactory(title="Alga")
    IncomeFactory(date=date(1999, 1, 5), price=90_000, income_type=alga)
    IncomeFactory(date=date(1998, 1, 5), price=80_000, income_type=alga)
    IncomeFactory(date=date(1998, 12, 5), price=5_000, income_type=alga)

    content = client_logged.get(reverse("incomes:tab_index")).content.decode()

    assert stat_cards(content) == [
        ("Šiais metais", "900", "Pernai 800"),
        ("Per mėnesį", "100", "9 mėnesiai"),
        ("Didžiausia rūšis", "Alga", "100% metų sumos"),
    ]
    assert stat_card_tooltips(content) == [
        "Metų suma, padalinta iš prabėgusių mėnesių",
        "Didžiausią šių metų dalį sudaranti pajamų rūšis",
    ]


@time_machine.travel("1999-09-15")
def test_overview_charts_the_year_against_last_year_to_the_same_day(client_logged):
    IncomeFactory(date=date(1999, 2, 5), price=90_000)
    IncomeFactory(date=date(1998, 9, 10), price=80_000)
    IncomeFactory(date=date(1998, 9, 20), price=5_000)

    content = client_logged.get(reverse("incomes:tab_index")).content.decode()
    chart = json.loads(
        re.search(r'id="chart-months-data"[^>]*>(.*?)</script>', content)[1]
    )
    data = {series["name"]: series["data"] for series in chart["series"]}

    assert (data["1999"], data["1998"]) == (
        [0.0, 900.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 800.0],
    )


def test_quick_add_offers_its_pills(client_logged):
    content = client_logged.get(reverse("incomes:index")).content.decode()

    assert quick_add_pills(content) == [
        ("button", "types", 'hx-get="/incomes/type/new/"', "Pridėti pajamų rūšį"),
        ("button", "", 'hx-get="/incomes/new/"', "Pridėti pajamas"),
    ]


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


@pytest.mark.parametrize(
    "url", ["incomes:list", "incomes:tab_types"], ids=["list", "types"]
)
def test_each_list_draws_its_table_shell(client_logged, url):
    IncomeFactory()

    actual = client_logged.get(reverse(url)).content.decode("utf-8")

    assert re.search(
        element("table", "main", "striped", "hover", "sticky-table"), actual
    )
