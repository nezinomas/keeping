import json
import re
from datetime import date

import pytest
import time_machine
from django.urls import reverse, reverse_lazy

from ...accounts.tests.factories import AccountFactory
from ...bookkeeping.tests.helper import quiet_build
from ...core.mixins import kwargs as core_kwargs
from ...core.tests.utils import (
    clean_content,
    count_queries,
    divider,
    edit_row_opening,
    element,
    field_errors,
    hook,
    hooks_of,
    quick_add_pills,
    stat_card_tooltips,
    stat_cards,
    view_for,
)
from .. import models
from ..forms import ExpenseNameChoicesMixin
from ..forms_import import ReviewLineForm
from ..views import expenses as expense_views
from ..views import expenses_import
from ..views.expenses import Lists, LoadExpenseName
from ..views.expenses_type import TabTypes
from .factories import ExpenseFactory, ExpenseNameFactory, ExpenseTypeFactory

pytestmark = pytest.mark.django_db


@pytest.fixture()
def type_with_two_names():
    expense_type = ExpenseTypeFactory()
    ExpenseNameFactory(title="F", parent=expense_type)
    ExpenseNameFactory(title="S", parent=expense_type, valid_for=1999)
    return expense_type


DATE_CELL = re.compile(rf"<td {hook('main__date')}>(\d{{4}}-\d\d-\d\d)</td>")


def _active_tab(name):
    return rf'id="tab-{name}"(?=[^>]*{hook("tab")})(?=[^>]*{hook("active")})'


def _marked(month):
    return rf'aria-current="true" hx-get="/expenses/data/{month}/" hx-push-url="true"'


def _open_month(month):
    # each pattern names the element that carries the url: the filter line lists
    # every month, and the Reset button and the tab's reload share the tab's url
    return [
        rf'id="data"[^>]*hx-get="/expenses/list/{month}/"',
        rf'{hook("button-secondary")}\s+hx-get="/expenses/data/{month}/"',
        _marked(month),
        rf'<div hx-get="/expenses/data/{month}/" hx-target="#tab_content"',
    ]


# the travel's month, which the subnav's Duomenys opens from any month's page
SUBNAV_DUOMENYS_AT_TODAY = r'id="tab-data"[^>]*hx-get="/expenses/data/2/"'


@pytest.mark.parametrize(
    "url_name, kwargs, query, expected, absent",
    [
        pytest.param(
            "expenses:index",
            {},
            {},
            [_active_tab("index")],
            [_active_tab("data")],
            id="overview",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "2"},
            {},
            [_active_tab("data"), *_open_month(2)],
            [_active_tab("index"), _marked(3)],
            id="data_this_month",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "3"},
            {},
            [_active_tab("data"), *_open_month(3), SUBNAV_DUOMENYS_AT_TODAY],
            [_marked(2)],
            id="nav_month",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "3"},
            {"month": "5"},
            [_active_tab("data"), *_open_month(3)],
            [_marked(5)],
            id="the_path_wins_over_a_query",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "all"},
            {},
            [_active_tab("data"), *_open_month("all"), SUBNAV_DUOMENYS_AT_TODAY],
            [_marked(2)],
            id="all",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "13"},
            {},
            [_active_tab("data"), *_open_month(2)],
            [_marked("all"), _marked(13)],
            id="13_falls_back",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "3"},
            {"search": "zzz"},
            [_active_tab("data"), _marked("all")],
            [_marked(3)],
            id="a_search_marks_all_records",
        ),
    ],
)
@time_machine.travel("1999-02-08")
def test_the_page_opens_the_tab_and_month_its_url_names(
    client_logged, url_name, kwargs, query, expected, absent
):
    url = reverse(url_name, kwargs=kwargs)
    content = client_logged.get(url, query).content.decode()

    assert (
        [pattern for pattern in expected if not re.search(pattern, content)],
        [pattern for pattern in absent if re.search(pattern, content)],
    ) == ([], [])


@pytest.mark.parametrize("path", ["/expenses/data/", "/expenses/list/", "/expenses/3/"])
def test_duomenys_and_its_list_have_no_route_without_a_month(client_logged, path):
    assert client_logged.get(path).status_code == 404


def test_a_tab_url_visited_plainly_returns_the_whole_page(client_logged):
    content = client_logged.get(reverse("expenses:tab_index")).content.decode()

    assert re.search(rf'<div {hook("tabs")} role="tablist"', content)


def test_quick_add_offers_its_pills(client_logged):
    content = client_logged.get(reverse("expenses:tab_index")).content.decode()

    assert quick_add_pills(content) == [
        ("a", "", 'href="/expenses/import/"', "Importuoti čekį"),
        ("button", "", 'hx-get="/expenses/new/"', "Pridėti išlaidas"),
        ("button", "types", 'hx-get="/expenses/type/new/"', "Pridėti išlaidų rūšį"),
        (
            "button",
            "types",
            'hx-get="/expenses/name/new/"',
            "Pridėti išlaidų pavadinimą",
        ),
    ]


def test_a_tab_url_requested_by_htmx_returns_the_fragment_alone(client_logged):
    content = client_logged.get(
        reverse("expenses:tab_index"), headers={"HX-Request": "true"}
    ).content.decode()

    assert "<title>Išlaidos | Apžvalga</title>" in content
    assert 'role="tablist"' not in content
    assert not re.search(hook("quick-add"), content)


def _expense_under_its_own_name(i, account):
    expense_type = ExpenseTypeFactory(title=f"T{i}")
    name = ExpenseNameFactory(title=f"N{i}", parent=expense_type)
    ExpenseFactory(expense_type=expense_type, expense_name=name, account=account)


@pytest.mark.parametrize(
    "url_name, kwargs",
    [
        pytest.param("expenses:tab_index", {}, id="expenses:tab_index"),
        pytest.param("expenses:list", {"month": "all"}, id="expenses:list"),
        pytest.param("expenses:tab_types", {}, id="expenses:tab_types"),
    ],
)
def test_tab_query_count_does_not_grow_with_the_expenses(
    main_user, client_logged, url_name, kwargs
):
    url = reverse(url_name, kwargs=kwargs)
    account = AccountFactory()
    with quiet_build(main_user):
        for i in range(2):
            _expense_under_its_own_name(i, account)
    fragment = {"HX-Request": "true"}
    two = count_queries(lambda: client_logged.get(url, headers=fragment))

    with quiet_build(main_user):
        for i in range(2, 6):
            _expense_under_its_own_name(i, account)
    six = count_queries(lambda: client_logged.get(url, headers=fragment))

    assert six == two


def _spend(name, cents, when):
    ExpenseFactory(date=when, price=cents, expense_type=name.parent, expense_name=name)


def test_types_tab_lists_each_type_with_its_names_beneath(client_logged):
    food = ExpenseTypeFactory(title="Maistas")
    milk = ExpenseNameFactory(title="Pienas", parent=food)
    bread = ExpenseNameFactory(title="Duona", parent=food)
    ExpenseNameFactory(title="Sūris", parent=food)
    soap = ExpenseNameFactory(
        title="Muilas", parent=ExpenseTypeFactory(title="Buitinės")
    )
    ExpenseTypeFactory(title="Tuščia")
    _spend(milk, 60_000, date(1999, 2, 5))
    _spend(milk, 20_000, date(1998, 1, 1))
    _spend(bread, 30_000, date(1999, 3, 7))
    _spend(soap, 10_000, date(1999, 4, 1))

    content = client_logged.get(reverse("expenses:tab_types")).content.decode()

    def figures(*values):
        return r"\s*".join(
            rf"<td {hook('main__figure')}>{value}</td>" for value in values
        )

    def cells(this_year, last_year, share, last_expense):
        return rf"{figures(this_year, last_year, share)}\s*<td>{last_expense}</td>"

    def name_cells(this_year, last_year, share, last_expense):
        share_cell = (
            element("td", "main__figure", "main__share") + rf"[^>]*>{share}</td>"
        )
        return r"\s*".join(
            (figures(this_year, last_year), share_cell, f"<td>{last_expense}</td>")
        )

    rows = [
        rf"<tbody>\s*<tr[^>]* {hook('main__group')}>\s*"
        r"<td>Buitinės</td>\s*" + cells(100, "–", "10%", "1999-04-01"),
        rf"<tr[^>]*>\s*<td {hook('main__child')}>Muilas</td>\s*"
        + name_cells(100, "–", "100%", "1999-04-01"),
        rf"</tbody>\s*<tbody>\s*<tr[^>]* {hook('main__group')}>\s*"
        r"<td>Maistas</td>\s*" + cells(900, 200, "90%", "1999-03-07"),
        rf"<tr[^>]*>\s*<td {hook('main__child')}>Duona</td>\s*"
        + name_cells(300, "–", "33%", "1999-03-07"),
        rf"<tr[^>]*>\s*<td {hook('main__child')}>Pienas</td>\s*"
        + name_cells(600, 200, "67%", "1999-02-05"),
        rf"<tr[^>]*>\s*<td {hook('main__child')}>Sūris</td>\s*"
        + name_cells("–", "–", "–", "–"),
        rf"</tbody>\s*<tbody>\s*<tr[^>]* {hook('main__group')}>\s*"
        r"<td>Tuščia</td>\s*" + cells("–", "–", "–", "–"),
        rf"</tbody>\s*<tfoot>\s*<tr {hook('main__total')}>\s*"
        r"<td>Viso</td>\s*" + figures("1.000", 200, "100%"),
    ]
    assert re.search(r"[\s\S]*?".join(rows), content)


@pytest.mark.parametrize(
    "necessary, title_cell",
    [
        (True, rf"Būstas <span {hook('main__mark')}>būtinos</span></td>"),
        (False, "<td>Būstas</td>"),
    ],
    ids=["necessary_reads_its_caption", "other_has_none"],
)
def test_types_tab_captions_a_necessary_type(client_logged, necessary, title_cell):
    ExpenseTypeFactory(title="Būstas", necessary=necessary)

    content = client_logged.get(reverse("expenses:tab_types")).content.decode()

    assert re.search(title_cell, content)


def test_types_tab_of_a_past_year_shows_its_own_last_expense(client_logged):
    milk = ExpenseNameFactory(title="Pienas", parent=ExpenseTypeFactory(title="M"))
    _spend(milk, 100, date(1999, 5, 5))
    _spend(milk, 100, date(2000, 2, 2))

    content = client_logged.get(reverse("expenses:tab_types")).content.decode()

    assert "<td>1999-05-05</td>" in content
    assert "2000-02-02" not in content


def test_types_tab_lists_a_name_limited_to_another_year_with_its_year(client_logged):
    food = ExpenseTypeFactory(title="Maistas")
    ExpenseNameFactory(title="Senas", parent=food, valid_for=1998)
    ExpenseNameFactory(title="Šių metų", parent=food, valid_for=1999)

    content = client_logged.get(reverse("expenses:tab_types")).content.decode()

    assert (
        re.findall(
            rf"<td {hook('main__child')}>([^<]*) <span {hook('main__year')}>(\d+)</span></td>",
            content,
        ),
        bool(re.search(hook("filter-line"), content)),
    ) == ([("Šių metų", "1999"), ("Senas", "1998")], False)


def _row_classes(content, link):
    """The class value of the row `link` edits, "" when the row has none."""
    found = re.search(
        rf'{re.escape(edit_row_opening(link))}(?: class="([^"]*)")?>', content
    )
    assert found, f"no row edited by {link}"
    return found[1] or ""


def test_types_tab_edits_each_type_and_name_from_its_row(client_logged):
    food = ExpenseTypeFactory(title="Maistas")
    milk = ExpenseNameFactory(title="Pienas", parent=food)
    type_link = reverse("expenses:type_update", kwargs={"pk": food.pk})
    name_link = reverse("expenses:name_update", kwargs={"pk": milk.pk})

    content = client_logged.get(reverse("expenses:tab_types")).content.decode()

    rows = [
        (
            hooks_of(_row_classes(content, link), "main__group"),
            bool(
                re.search(
                    rf'<a role="button" hx-get="{link}"[^>]*{hook("edit")}', content
                )
            ),
        )
        for link in (type_link, name_link)
    ]
    assert rows == [(("main__group",), True), ((), True)]


def _type_update_url():
    return reverse("expenses:type_update", kwargs={"pk": ExpenseTypeFactory().pk})


def _name_update_url():
    return reverse("expenses:name_update", kwargs={"pk": ExpenseNameFactory().pk})


@pytest.mark.parametrize(
    "url_of, with_parent",
    [
        pytest.param(lambda: reverse("expenses:type_new"), False, id="type_new"),
        pytest.param(_type_update_url, False, id="type"),
        pytest.param(lambda: reverse("expenses:name_new"), True, id="name_new"),
        pytest.param(_name_update_url, True, id="name"),
    ],
)
def test_type_and_name_forms_reload_the_open_tab(client_logged, url_of, with_parent):
    data = {"title": "TTT"}
    if with_parent:
        data["parent"] = ExpenseTypeFactory(title="P").pk

    response = client_logged.post(url_of(), data, headers={"HX-Request": "true"})

    assert response.headers["HX-Trigger"] == '{"reload": {}}'


@pytest.mark.parametrize(
    "today, expenses, cards, tooltips, empty",
    [
        pytest.param(
            "1999-09-15",
            [
                (date(1999, 2, 5), 90_000),
                (date(1999, 11, 5), 60_000),
                (date(1998, 1, 5), 80_000),
                (date(1998, 12, 5), 5_000),
            ],
            [
                ("Šiais metais", "900", "Pernai 800"),
                ("Per mėnesį", "100", "9 mėnesiai"),
                ("Didžiausia rūšis", "Maistas", "100% metų sumos"),
            ],
            [
                "Metų suma, padalinta iš prabėgusių mėnesių",
                "Didžiausią šių metų dalį sudaranti išlaidų rūšis",
            ],
            0,
            id="a_running_year_to_its_boundary",
        ),
        pytest.param(
            "2000-06-01",
            [(date(1999, 3, 5), 60_000), (date(1998, 12, 5), 5_000)],
            [
                ("Šiais metais", "600", "Pernai 50"),
                ("Per mėnesį", "50", "12 mėnesių"),
                ("Didžiausia rūšis", "Maistas", "100% metų sumos"),
            ],
            [
                "Metų suma, padalinta iš prabėgusių mėnesių",
                "Didžiausią šių metų dalį sudaranti išlaidų rūšis",
            ],
            0,
            id="a_past_year_reads_the_whole_year",
        ),
        pytest.param(
            "2000-06-01",
            [(date(1998, 3, 5), 10_000)],
            [
                ("Šiais metais", "&mdash;", ""),
                ("Per mėnesį", "&mdash;", ""),
                ("Didžiausia rūšis", "&mdash;", ""),
            ],
            [],
            3,
            id="an_empty_year_is_three_empty_cards",
        ),
    ],
)
def test_overview_states_its_year(
    client_logged, today, expenses, cards, tooltips, empty
):
    food = ExpenseTypeFactory(title="Maistas")
    for expense_date, price in expenses:
        ExpenseFactory(date=expense_date, price=price, expense_type=food)

    with time_machine.travel(today):
        content = client_logged.get(reverse("expenses:tab_index")).content.decode()

    assert stat_cards(content) == cards
    assert stat_card_tooltips(content) == tooltips
    assert len(re.findall(element("div", "trend-card__value--empty"), content)) == empty


@time_machine.travel("1999-09-15")
def test_overview_charts_the_year_against_last_year_to_the_same_day(client_logged):
    ExpenseFactory(date=date(1999, 2, 5), price=90_000)
    ExpenseFactory(date=date(1998, 9, 10), price=80_000)
    ExpenseFactory(date=date(1998, 9, 20), price=5_000)

    content = client_logged.get(reverse("expenses:tab_index")).content.decode()
    chart = json.loads(
        re.search(r'id="chart-months-data"[^>]*>(.*?)</script>', content)[1]
    )
    data = {series["name"]: series["data"] for series in chart["series"]}

    assert (data["1999"], data["1998"]) == (
        [0.0, 900.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 800.0],
    )
    assert re.search(
        rf"<h2 {hook('panel__title')}>Išlaidos per mėnesį</h2>\s*"
        r'<div id="chart-months-container">',
        content,
    )


def test_the_navbar_opens_duomenys_at_each_month_and_all(client_logged):
    content = client_logged.get(reverse("expenses:tab_index")).content.decode()

    assert re.findall(r'href="(/expenses/data/[^"]*)"', content) == [
        *(f"/expenses/data/{month}/" for month in range(1, 13)),
        "/expenses/data/all/",
    ]


YEAR_DATES = [date(1998, 1, 1), date(1999, 1, 1), date(1999, 2, 1)]


@pytest.mark.parametrize(
    "today, dates, kwargs, query, expected",
    [
        pytest.param(
            "1999-02-08",
            [date(1999, 1, 1), date(1999, 2, 7)],
            {"month": "1"},
            {},
            [date(1999, 1, 1)],
            id="path_month",
        ),
        pytest.param(
            "1999-02-08",
            [date(1999, 1, 1), date(1999, 2, 7)],
            {"month": "1"},
            {"month": "2"},
            [date(1999, 1, 1)],
            id="the_path_wins_over_a_query",
        ),
        pytest.param(
            "1999-01-01",
            YEAR_DATES,
            {"month": "1"},
            {},
            [date(1999, 1, 1)],
            id="month_in_user_year",
        ),
        pytest.param(
            "1999-01-01",
            YEAR_DATES,
            {"month": "all"},
            {},
            [date(1999, 1, 1), date(1999, 2, 1)],
            id="all_is_the_year",
        ),
    ],
)
def test_expenses_list_filters_by_month(
    client_logged, today, dates, kwargs, query, expected
):
    for expense_date in dates:
        ExpenseFactory(date=expense_date)

    url = reverse("expenses:list", kwargs=kwargs)
    with time_machine.travel(today):
        content = client_logged.get(url, query).content.decode()

    listed = DATE_CELL.findall(content)
    assert sorted(listed) == [day.isoformat() for day in expected]


@pytest.mark.parametrize(
    "url_name, kwargs, read, expected",
    [
        pytest.param(
            "expenses:tab_index",
            {},
            lambda content: [
                card for card in stat_cards(content) if card[0] == "Per mėnesį"
            ],
            [("Per mėnesį", "100", "3 mėnesiai")],
            id="overview",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "13"},
            lambda content: bool(re.search(_open_month(3)[0], content)),
            True,
            id="duomenys",
        ),
        pytest.param(
            "expenses:list",
            {"month": "13"},
            DATE_CELL.findall,
            ["1999-03-05"],
            id="list",
        ),
    ],
)
def test_a_page_reads_the_views_today(
    client_logged, mocker, url_name, kwargs, read, expected
):
    mocker.patch.object(
        core_kwargs, "date", mocker.Mock(today=lambda: date(1999, 3, 8))
    )
    ExpenseFactory(date=date(1999, 3, 5), price=30_000)
    ExpenseFactory(date=date(1999, 11, 5))

    content = client_logged.get(reverse(url_name, kwargs=kwargs)).content.decode()

    assert read(content) == expected


@pytest.mark.parametrize(
    "url, query, expected",
    [
        pytest.param("/expenses/list/1/", {}, "Sausio mėnesį įrašų nėra.", id="month"),
        pytest.param("/expenses/list/all/", {}, "1999 metais įrašų nėra.", id="all"),
        pytest.param(
            "/expenses/list/13/", {}, "Vasario mėnesį įrašų nėra.", id="13_today"
        ),
        pytest.param(
            "/expenses/search/", {"search": "xxx"}, "Nieko nerasta", id="no_match"
        ),
        pytest.param(
            "/expenses/search/",
            {"page": 2, "search": "xxx"},
            "Nieko nerasta",
            id="no_match_on_page_2",
        ),
        pytest.param("/expenses/search/", {}, "Nieko nerasta", id="no_search_given"),
    ],
)
@time_machine.travel("1999-02-08")
def test_an_empty_list_draws_the_paper_notice(
    client_logged, main_user, url, query, expected
):
    main_user.year = 1999
    main_user.save()
    ExpenseFactory(date=date(1998, 5, 5))

    actual = client_logged.get(url, query).content.decode("utf-8")

    assert (
        bool(
            re.search(rf"<div {hook('alert')}>{expected}</div>", clean_content(actual))
        ),
        "alert-warning" in actual,
    ) == (True, False)


def test_a_duomenys_row_keeps_its_exception_mark_and_no_reload(client_logged):
    ExpenseFactory(date=date(1999, 1, 3), exception=True)

    url = reverse("expenses:list", kwargs={"month": 1})
    content = client_logged.get(url).content.decode("utf-8")

    assert re.search(
        element("td", "main__date", "exception") + r"[^>]*>1999-01-03</td>", content
    )
    assert not re.search(r'hx-trigger="[^"]*reload from:body', content)


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("/expenses/list/1/", id="list"),
        pytest.param("/expenses/load_expense_name/", id="load_expense_name"),
    ],
)
def test_anonymous_is_sent_to_login(client, url):
    # a view that serves anonymous crashes on its user: read that as a status, not an error
    client.raise_request_exception = False
    response = client.get(url)

    assert response.status_code == 302
    assert response.url == f"{reverse('users:login')}?next={url}"


@time_machine.travel("1974-08-08")
def test_expenses_load_new_form(main_user, client_logged):
    main_user.year = 3000
    main_user.save()

    url = reverse("expenses:new")

    response = client_logged.get(url)
    actual = clean_content(response.content.decode("utf-8"))

    assert '<input type="text" name="date" value="3000-08-08"' in actual
    assert "Įrašyti</button>" in actual
    assert "Įrašyti ir uždaryti</button>" in actual


def test_expenses_new_form_file_control_speaks_the_app_language(client_logged):
    url = reverse("expenses:new")

    text = client_logged.get(url).content.decode()

    assert re.search(
        rf"<span {hook('file-input__button')}>Pasirinkti failą</span>", text
    )
    assert 'data-empty="Failas nepasirinktas"' in text


def test_expenses_save(client_logged):
    account = AccountFactory(title="Kasa")
    expense_type = ExpenseTypeFactory(title="Maistas")
    expense_name = ExpenseNameFactory(title="Duona", parent=expense_type)

    data = {
        "date": "1999-01-01",
        "price": 0.01,
        "quantity": 33,
        "account": account.pk,
        "expense_type": expense_type.pk,
        "expense_name": expense_name.pk,
    }

    url = reverse("expenses:new")
    client_logged.post(url, data, follow=True)

    actual = models.Expense.objects.last()
    assert actual.date == date(1999, 1, 1)
    assert actual.price == 1
    assert actual.quantity == 33
    assert actual.account.title == "Kasa"
    assert actual.expense_type.title == "Maistas"
    assert actual.expense_name.title == "Duona"


@pytest.mark.parametrize(
    "url",
    [
        pytest.param(lambda expense: reverse("expenses:new"), id="new"),
        pytest.param(
            lambda expense: reverse("expenses:update", kwargs={"pk": expense.pk}),
            id="update",
        ),
    ],
)
def test_a_save_without_htmx_lands_on_duomenys_at_the_saved_month(client_logged, url):
    expense = ExpenseFactory(date=date(1999, 1, 1))
    data = {
        "date": "1999-05-03",
        "price": 1,
        "quantity": 1,
        "account": expense.account.pk,
        "expense_type": expense.expense_type.pk,
        "expense_name": expense.expense_name.pk,
    }

    response = client_logged.post(url(expense), data)

    assert response.status_code == 302
    assert response["Location"] == "/expenses/data/5/"


def test_expenses_save_invalid_data(client_logged):
    data = {
        "date": "x",
        "price": "x",
        "quantity": 0,
        "account": "x",
        "expense_type": "x",
    }

    url = reverse("expenses:new")
    content = client_logged.post(url, data).content.decode()

    assert dict(field_errors(content)) == {
        "date": "Įveskite tinkamą datą.",
        "account": "Pasirinkite tinkamą reikšmę. Parinkta reikšmė nėra galima.",
        "expense_type": "Pasirinkite tinkamą reikšmę. Parinkta reikšmė nėra galima.",
        "expense_name": "Šis laukas yra privalomas.",
        "quantity": "Įsitikinkite, kad reikšmė yra didesnė arba lygi 1.",
        "price": "Įveskite skaičių.",
    }
    assert not models.Expense.objects.exists()


def test_expenses_load_update_form(client_logged):
    expense = ExpenseFactory()

    url = reverse("expenses:update", kwargs={"pk": expense.pk})
    response = client_logged.get(url)
    actual = clean_content(response.content.decode("utf-8"))

    assert "Atnaujinti ir uždaryti</button>" in actual


def test_expenses_load_update_form_field_values(client_logged):
    food = ExpenseTypeFactory(title="Maistas")
    expense = ExpenseFactory(
        date=date(1999, 1, 3),
        price=1,
        quantity=7,
        remark="Pastaba",
        account=AccountFactory(title="Kasa"),
        expense_type=food,
        expense_name=ExpenseNameFactory(title="Duona", parent=food),
    )

    url = reverse("expenses:update", kwargs={"pk": expense.pk})
    form = client_logged.get(url).content.decode()

    assert '<input type="text" name="date" value="1999-01-03"' in form
    assert f'<option value="{expense.account.pk}" selected>Kasa</option>' in form
    assert f'<option value="{food.pk}" selected>Maistas</option>' in form
    assert f'<option value="{expense.expense_name.pk}" selected>Duona</option>' in form
    assert '<input type="number" name="quantity" value="7"' in form
    assert '<input type="text" name="price" value="0.01"' in form
    assert re.search(r'<textarea name="remark"[^>]*>\s*Pastaba</textarea>', form)


def _update_data(expense, **overrides):
    return {
        "price": 150,
        "quantity": 33,
        "date": expense.date,
        "remark": "Pastaba",
        "account": expense.account.pk,
        "expense_type": expense.expense_type.pk,
        "expense_name": expense.expense_name.pk,
        **overrides,
    }


@pytest.mark.parametrize(
    "account_fields, created, price, posted_date, expected_price",
    [
        pytest.param({}, {}, 150, "1999-12-31", 15_000, id="saves_posted_values"),
        pytest.param({}, {}, 150, "2010-12-31", 15_000, id="to_another_year"),
        pytest.param(
            {},
            {"date": date(2000, 3, 3), "price": 477},
            4.89,
            "2000-03-04",
            489,
            id="float_price_is_whole_cents",
        ),
        pytest.param(
            {},
            {"date": date(1974, 12, 12)},
            0.01,
            "1998-12-12",
            1,
            id="past_record",
        ),
        pytest.param(
            {"title": "XXX", "closed": 2000},
            {"date": date(1999, 1, 1)},
            150,
            "1999-01-01",
            15_000,
            id="price_for_closed_account",
        ),
    ],
)
def test_expenses_update(
    client_logged, account_fields, created, price, posted_date, expected_price
):
    expense = ExpenseFactory(account=AccountFactory(**account_fields), **created)
    new_type = ExpenseTypeFactory(title="XXX")
    new_name = ExpenseNameFactory(title="YYY", parent=new_type)
    data = _update_data(
        expense,
        price=price,
        date=posted_date,
        expense_type=new_type.pk,
        expense_name=new_name.pk,
    )
    url = reverse("expenses:update", kwargs={"pk": expense.pk})

    client_logged.post(url, data)

    actual = models.Expense.objects.get(pk=expense.pk)
    assert actual.date == date.fromisoformat(posted_date)
    assert actual.price == expected_price
    assert actual.quantity == 33
    assert actual.account == expense.account
    assert actual.expense_type.title == "XXX"
    assert actual.expense_name.title == "YYY"
    assert actual.remark == "Pastaba"


def test_expenses_update_with_closed_account_date_greater_than_closed_value(
    client_logged,
):
    account = AccountFactory(title="XXX", closed=2000)
    expense = ExpenseFactory(account=account, date=date(1999, 1, 1))
    url = reverse("expenses:update", kwargs={"pk": expense.pk})

    response = client_logged.post(url, _update_data(expense, date="2023-1-1"))

    assert dict(field_errors(response.content.decode())) == {
        "date": "Data negali būti vėlesnė nei sąskaitos uždarymo data. "
        "Sąskaita buvo uždaryta 2000."
    }


def _other_journals_expense(journal):
    return ExpenseFactory(
        expense_type=ExpenseTypeFactory(title="yyy", journal=journal),
        account=AccountFactory(title="a2", journal=journal),
    )


def _other_journals_type(journal):
    return ExpenseTypeFactory(title="yyy", journal=journal)


def _other_journals_name(journal):
    return ExpenseNameFactory(parent=ExpenseTypeFactory(title="yyy", journal=journal))


@pytest.mark.parametrize(
    "url_name, other_row",
    [
        pytest.param("expenses:update", _other_journals_expense, id="expense"),
        pytest.param("expenses:delete", _other_journals_expense, id="expense_delete"),
        pytest.param("expenses:type_update", _other_journals_type, id="type"),
        pytest.param("expenses:name_update", _other_journals_name, id="name"),
    ],
)
def test_a_form_does_not_load_another_journals_row(
    client_logged, second_user, url_name, other_row
):
    other = other_row(second_user.journal)

    response = client_logged.get(reverse(url_name, kwargs={"pk": other.pk}))

    assert response.status_code == 404


def test_expenses_data_search_form(client_logged):
    url = reverse("expenses:tab_data", kwargs={"month": "1"})
    response = client_logged.get(url).content.decode("utf-8")

    assert '<input type="search" name="search"' in response
    assert re.search(
        rf'id="search-form"\s+hx-get="{url}"\s+hx-target="#tab_content"', response
    )


@pytest.mark.parametrize(
    "query, data_url, tab_url",
    [
        pytest.param(
            "?search=zzz",
            "/expenses/search/?search=zzz",
            "/expenses/data/all/?search=zzz",
            id="search",
        ),
        pytest.param(
            "?search=zzz&page=2",
            "/expenses/search/?search=zzz&amp;page=2",
            "/expenses/data/all/?search=zzz&amp;page=2",
            id="search_page",
        ),
    ],
)
def test_duomenys_search_lives_in_its_url(client_logged, query, data_url, tab_url):
    url = reverse("expenses:tab_data", kwargs={"month": "all"})
    content = client_logged.get(f"{url}{query}", headers={"HX-Request": "true"})
    content = content.content.decode("utf-8")

    assert re.search(rf'id="data"[^>]*hx-get="{re.escape(data_url)}"', content)
    assert re.search(
        rf'hx-get="{re.escape(tab_url)}" hx-target="#tab_content"', content
    )


@pytest.mark.parametrize(
    "price, expected",
    [
        pytest.param(7777, "77,77", id="converted"),
        pytest.param(100_000, "1.000,00", id="with_thousands"),
    ],
)
def test_expenses_list_price_converted(client_logged, price, expected):
    food = ExpenseTypeFactory(title="Maistas")
    ExpenseFactory(
        date=date(1999, 1, 3),
        price=price,
        quantity=13,
        expense_type=food,
        expense_name=ExpenseNameFactory(title="Duona", parent=food),
    )

    url = reverse("expenses:list", kwargs={"month": 1})
    content = client_logged.get(url).content.decode("utf-8")

    assert re.findall(
        rf"<tr hx-get=[^>]*>\s*<td {hook('main__date')}>([^<]*)</td>\s*"
        r"<td\b[^>]*>([^<]*)</td>\s*<td\b[^>]*>([^<]*)</td>\s*"
        rf"<td {hook('main__figure')}>([^<]*)</td>\s*<td {hook('main__figure')}>([^<]*)</td>",
        content,
    ) == [("1999-01-03", "Maistas", "Duona", "13", expected)]


def test_view_expenses_delete_load_form(client_logged):
    food = ExpenseTypeFactory(title="Maistas")
    expense = ExpenseFactory(
        date=date(1999, 1, 3),
        expense_type=food,
        expense_name=ExpenseNameFactory(title="Duona", parent=food),
    )

    url = reverse("expenses:delete", kwargs={"pk": expense.pk})
    response = client_logged.get(url)

    actual = response.content.decode("utf-8")

    assert re.search(
        rf'<form method="POST" id="delete-form"[^>]*hx-post="{url}"', actual
    )
    assert (
        "Ar tikrai norite ištrinti: <strong>1999-01-03/Maistas/Duona</strong>?"
    ) in actual


def test_view_expenses_delete(client_logged):
    expense = ExpenseFactory()

    url = reverse("expenses:delete", kwargs={"pk": expense.pk})

    client_logged.post(url)

    assert models.Expense.objects.all().count() == 0


def test_expenses_delete_other_journal_post_form(client_logged, second_user):
    other_type = ExpenseTypeFactory(title="yyy", journal=second_user.journal)
    other_expense = ExpenseFactory(
        expense_type=other_type,
        account=AccountFactory(title="A2", journal=second_user.journal),
        price=666,
    )

    url = reverse("expenses:delete", kwargs={"pk": other_expense.pk})
    client_logged.post(url)

    assert models.Expense.objects.all().count() == 1


@pytest.mark.parametrize(
    "url_of",
    [
        pytest.param(lambda: reverse("expenses:new"), id="new"),
        pytest.param(
            lambda: reverse("expenses:update", kwargs={"pk": ExpenseFactory().pk}),
            id="update",
        ),
        pytest.param(lambda: reverse("expenses:type_new"), id="type_new"),
        pytest.param(lambda: reverse("expenses:name_new"), id="name_new"),
        pytest.param(_type_update_url, id="type_update"),
        pytest.param(_name_update_url, id="name_update"),
    ],
)
def test_each_form_posts_to_its_url(client_logged, url_of):
    url = url_of()
    actual = client_logged.get(url).content.decode("utf-8")

    assert re.search(rf'id="generic-form"[^>]*hx-post="{url}"', actual)


def test_expense_name_save_data(client_logged):
    url = reverse("expenses:name_new")
    expense_type = ExpenseTypeFactory()

    data = {"title": "TTT", "parent": expense_type.pk}

    client_logged.post(url, data)

    actual = models.ExpenseName.objects.get()
    assert actual.title == "TTT"
    assert actual.parent == expense_type


def test_expense_name_save_invalid_data(client_logged):
    data = {"title": "x", "parent": 0}

    url = reverse("expenses:name_new")

    content = client_logged.post(url, data).content.decode()

    assert dict(field_errors(content)) == {
        "parent": "Pasirinkite tinkamą reikšmę. Parinkta reikšmė nėra galima.",
        "title": "Įsitikinkite, kad reikšmė sudaryta iš nemažiau kaip 3 ženklų "
        "(dabartinis ilgis 1).",
    }
    assert not models.ExpenseName.objects.exists()


def test_expense_name_load_for_form_for_update(client_logged):
    expense_name = ExpenseNameFactory(title="XXX")

    url = reverse("expenses:name_update", kwargs={"pk": expense_name.pk})
    response = client_logged.get(url)
    actual = response.content.decode("utf-8")

    assert '<input type="text" name="title" value="XXX"' in actual


def test_expense_name_update(client_logged):
    expense_name = ExpenseNameFactory()

    data = {"title": "TTT", "valid_for": 1999, "parent": expense_name.parent.pk}
    url = reverse("expenses:name_update", kwargs={"pk": expense_name.pk})

    client_logged.post(url, data)

    expense_name.refresh_from_db()
    assert expense_name.title == "TTT"
    assert expense_name.valid_for == 1999


def _name_options(response):
    content = response.content.decode()
    # the empty choice opens every rendered dropdown, so a blank page is not "no names"
    assert content.lstrip().startswith('<option value="">- Pasirinkti -</option>')
    return sorted(re.findall(r'<option value="\d+">([^<]*)</option>', content))


@pytest.mark.usefixtures("type_with_two_names")
@pytest.mark.parametrize(
    "expense_type",
    [
        pytest.param("", id="empty_parent"),
        pytest.param("abc", id="type_not_integer"),
    ],
)
def test_load_expense_name_without_a_type_is_missing(client_logged, expense_type):
    url = reverse("expenses:load_expense_name")
    response = client_logged.get(url, {"expense_type": expense_type})

    assert _name_options(response) == []


@pytest.mark.parametrize(
    "names, type_field, params, expected",
    [
        pytest.param(
            [{"title": "N"}],
            "form-3-expense_type",
            {"prefix": "form-3"},
            ["N"],
            id="prefix",
        ),
        pytest.param(
            [{"title": "N"}],
            "expense_type",
            {"prefix": "form-3"},
            [],
            id="prefix_reads_only_prefixed_field",
        ),
        pytest.param(
            [
                {"title": "N-default"},
                {"title": "N-1999", "valid_for": 1999},
                {"title": "N-1998", "valid_for": 1998},
            ],
            "expense_type",
            {},
            ["N-1999", "N-default"],
            id="user_year",
        ),
        pytest.param(
            [{"title": "N-default"}, {"title": "N-2005", "valid_for": 2005}],
            "expense_type",
            {"year": 2005},
            ["N-2005", "N-default"],
            id="year",
        ),
        pytest.param(
            [{"title": "N-2005", "valid_for": 2005}],
            "expense_type",
            {"year": 2006},
            [],
            id="year_excludes_other_year",
        ),
        pytest.param(
            [{"title": "N", "valid_for": 2005}],
            "form-3-expense_type",
            {"prefix": "form-3", "year": 2005},
            ["N"],
            id="prefix_and_year",
        ),
        pytest.param(
            [{"title": "N"}],
            "expense_type",
            {"year": "abc"},
            ["N"],
            id="year_not_integer_falls_back_to_user_year",
        ),
    ],
)
def test_load_expense_name_reads_prefix_and_year(
    client_logged, names, type_field, params, expected
):
    expense_type = ExpenseTypeFactory()
    for name in names:
        ExpenseNameFactory(parent=expense_type, **name)

    url = reverse("expenses:load_expense_name")
    response = client_logged.get(url, {type_field: expense_type.pk} | params)

    assert _name_options(response) == expected


def test_load_expense_name_other_journal_type_yields_no_names(
    client_logged, second_user
):
    other_type = ExpenseTypeFactory(journal=second_user.journal)
    ExpenseNameFactory(title="N", parent=other_type)

    url = reverse("expenses:load_expense_name")
    response = client_logged.get(url, {"expense_type": other_type.pk})

    assert _name_options(response) == []


@pytest.mark.parametrize(
    "url, query, dates, rows",
    [
        pytest.param(
            reverse_lazy("expenses:search"),
            {"search": "type"},
            ["2000-01-15", "1999-01-15"],
            [("", "2000-01-15"), ("table-group-divider", "1999-01-15")],
            id="search_two_januaries",
        ),
        pytest.param(
            reverse_lazy("expenses:list", kwargs={"month": "all"}),
            {},
            ["1999-01-15", "1999-02-15", "1999-02-20"],
            [
                ("", "1999-02-20"),
                ("", "1999-02-15"),
                ("table-group-divider", "1999-01-15"),
            ],
            id="year_list_two_months",
        ),
    ],
)
def test_a_divider_opens_each_new_month(client_logged, url, query, dates, rows):
    for on in dates:
        ExpenseFactory(date=date.fromisoformat(on))

    content = client_logged.get(url, query).content.decode("utf-8")

    found = re.findall(
        r'<tr hx-get="[^"]*"[^>]*class="([^"]*)">'
        rf"\s*<td {hook('main__date')}>([\d-]+)</td>",
        content,
    )
    assert [(divider(classes), day) for classes, day in found] == rows


def test_search_found(client_logged):
    food = ExpenseTypeFactory(title="Maistas")
    ExpenseFactory(
        date=date(1999, 1, 3),
        remark="Pastaba",
        expense_type=food,
        expense_name=ExpenseNameFactory(title="Duona", parent=food),
    )

    url = reverse("expenses:search")
    response = client_logged.get(url, {"search": "maist"})
    actual = response.content.decode("utf-8")

    assert (
        DATE_CELL.findall(actual),
        re.findall(rf"<td {hook('remark')}>([^<]*)</td>", actual),
    ) == (["1999-01-03"], ["Pastaba"])


@pytest.mark.parametrize(
    "query, expected",
    [
        pytest.param({"search": "type"}, 50, id="first_page"),
        pytest.param({"page": 2, "search": "type"}, 1, id="second_page"),
    ],
)
def test_search_pagination(client_logged, query, expected):
    account = AccountFactory()
    expense_type = ExpenseTypeFactory()
    expense_name = ExpenseNameFactory()
    expenses = ExpenseFactory.build_batch(
        51, account=account, expense_type=expense_type, expense_name=expense_name
    )
    models.Expense.objects.bulk_create(expenses)

    url = reverse("expenses:search")
    content = client_logged.get(url, query).content.decode()

    assert content.count("<tr hx-get=") == expected
    # a page of the search reloads the tab at the url its search was pushed to
    links = re.findall(r'<a role="button"[^>]*hx-get="\?page=[^>]*>', content)
    assert ['hx-target="#tab_content"' in link for link in links] == [True, True]


def test_search_totals_row_sums_the_quantity_and_price_under_their_columns(
    client_logged,
):
    ExpenseFactory(price=100)
    ExpenseFactory(price=200, quantity=2, remark="xxx")
    ExpenseFactory(price=300, quantity=3, remark="xxx")

    url = reverse("expenses:search")
    actual = client_logged.get(url, {"search": "xxx"}).content.decode("utf-8")

    assert re.search(
        rf"<tfoot>\s*<tr {hook('main__total')}>\s*<td\b[^>]*>Viso</td>"
        r"\s*<td></td>\s*<td></td>\s*"
        rf"<td {hook('main__figure')}>5</td>\s*<td {hook('main__figure')}>5,00</td>\s*"
        r'<td colspan="5"></td>',
        actual,
    )
    assert "<caption>Vidutinė vieneto kaina: 1,00</caption>" in actual


def test_a_month_list_draws_no_average_and_no_totals_row(client_logged):
    ExpenseFactory()

    url = reverse("expenses:list", kwargs={"month": 1})
    actual = client_logged.get(url).content.decode("utf-8")

    assert "<caption>" not in actual
    assert "<tfoot>" not in actual


def _get(view):
    return view.get(view.request)


def _import_save(rf, user):
    request = rf.post("/")
    request.user = user

    return expenses_import.ImportSave().post(request)


class _Names(ExpenseNameChoicesMixin):
    def __init__(self, user):
        self.user = user


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            lambda rf, u: view_for(rf, u, expense_views.TabIndex).get_context_data(),
            id="tab_index",
        ),
        pytest.param(
            lambda rf, u: view_for(rf, u, TabTypes).get_context_data(), id="tab_types"
        ),
        pytest.param(lambda rf, u: view_for(rf, u, Lists).get_queryset(), id="list"),
        pytest.param(
            lambda rf, u: _get(view_for(rf, u, LoadExpenseName, "/?expense_type=1")),
            id="load_expense_name",
        ),
        pytest.param(lambda rf, u: _Names(u).names_year(), id="names_year"),
        pytest.param(lambda rf, u: _import_save(rf, u), id="import_save"),
        pytest.param(
            lambda rf, u: ReviewLineForm(user=u, year=1999), id="review_line_form"
        ),
    ],
)
def test_a_user_with_no_year_raises(rf, main_user, call):
    main_user.year = None

    with pytest.raises(ValueError, match="has no year"):
        call(rf, main_user)


COLUMN_HOOKS = ("text-left", "edit-col", "delete-col")
LEFT, EDIT, DELETE = ["text-left"], ["edit-col"], ["delete-col"]


@pytest.mark.parametrize(
    "cell, expected",
    [
        pytest.param(
            "th", [LEFT, LEFT, LEFT, [], [], LEFT, [], [], EDIT, DELETE], id="head"
        ),
        pytest.param(
            "td", [LEFT, LEFT, LEFT, [], [], LEFT, [], [], EDIT, DELETE], id="row"
        ),
    ],
)
def test_the_lists_columns_carry_their_alignment_hooks(client_logged, cell, expected):
    ExpenseFactory()

    url = reverse("expenses:list", kwargs={"month": "1"})
    content = client_logged.get(url).content.decode("utf-8")

    row = re.search(rf"<tr\b[^>]*>\s*<{cell}\b.*?</tr>", content, re.S).group()
    classes = [
        " ".join(re.findall(r'\bclass="([^"]*)"', attrs)).split()
        for attrs in re.findall(rf"<{cell}\b([^>]*)>", row)
    ]
    assert [
        [h for h in COLUMN_HOOKS if h in cell_classes] for cell_classes in classes
    ] == (expected)


def test_an_expense_row_opens_its_update_form(client_logged):
    obj = ExpenseFactory()

    content = client_logged.get(
        reverse("expenses:list", kwargs={"month": "all"})
    ).content.decode("utf-8")

    update = reverse("expenses:update", kwargs={"pk": obj.pk})
    assert edit_row_opening(update) in content


@pytest.mark.parametrize(
    ("url", "shell"),
    [
        (
            reverse_lazy("expenses:list", kwargs={"month": 1}),
            element(
                "table", "main", "expenses-table", "striped", "hover", "sticky-table"
            ),
        ),
        (
            reverse_lazy("expenses:tab_types"),
            element("table", "main", "striped", "hover", "sticky-table"),
        ),
    ],
    ids=["list", "types"],
)
def test_each_list_draws_its_table_shell(client_logged, url, shell):
    ExpenseFactory()

    actual = client_logged.get(url).content.decode("utf-8")

    assert re.search(shell, actual)
