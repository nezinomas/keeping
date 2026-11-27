import json
import re
from collections.abc import Callable
from datetime import date
from typing import NamedTuple

import pytest
import time_machine
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import escape

from ...core.tests.utils import (
    ANY_URL,
    count_queries,
    element,
    field_errors,
    form_posts_to,
    hook,
    hooks_of,
    nav_tabs,
    quick_add_pills,
    row_start,
    stat_card_values,
    view_for,
)
from ...expenses.tests.factories import ExpenseTypeFactory
from ...incomes.tests.factories import IncomeTypeFactory
from ...savings.tests.factories import SavingTypeFactory
from .. import forms, views
from ..services.model_services import IncomePlanModelService
from ..tabs import TABS
from .factories import (
    DayPlan,
    DayPlanFactory,
    ExpensePlan,
    ExpensePlanFactory,
    IncomePlan,
    IncomePlanFactory,
    NecessaryPlan,
    NecessaryPlanFactory,
    SavingPlan,
    SavingPlanFactory,
)

pytestmark = pytest.mark.django_db

TAB_PANELS = {
    "incomes": [("income-plans", "Pajamos")],
    "expenses": [
        ("necessary-expense-plans", "Būtinos išlaidos"),
        ("necessary-plans", "Papildomos būtinos išlaidos"),
        ("everyday-expense-plans", "Kasdienės išlaidos"),
    ],
    "savings": [("saving-plans", "Taupymas")],
    "day": [
        ("day-plans", "Suma dienai"),
        ("calculations-spend", "Kiek galiu išleisti per dieną"),
        ("calculations-check", "Patikra: ar telpa išlaidų planai"),
    ],
}

PLANS_TABLE_PANELS = {
    tab: [panel for panel, _ in panels if not panel.startswith("calculations-")]
    for tab, panels in TAB_PANELS.items()
}

MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)


class Kind(NamedTuple):
    factory: type
    model: type
    tab: str
    new: str
    update: str
    delete: str
    own_kwargs: Callable  # the url kwargs a plan adds to its year
    owner: Callable  # the rows a plan points at, as factory kwargs


INCOME = Kind(
    factory=IncomePlanFactory,
    model=IncomePlan,
    tab="plans:tab_incomes",
    new="plans:income_new",
    update="plans:income_update",
    delete="plans:income_delete",
    own_kwargs=lambda plan: {"income_type_id": plan.income_type.pk},
    owner=lambda **kwargs: {
        "income_type": IncomeTypeFactory(**{"title": "Income Type", **kwargs})
    },
)
EXPENSE = Kind(
    factory=ExpensePlanFactory,
    model=ExpensePlan,
    tab="plans:tab_expenses",
    new="plans:expense_new",
    update="plans:expense_update",
    delete="plans:expense_delete",
    own_kwargs=lambda plan: {"expense_type_id": plan.expense_type.pk},
    owner=lambda **kwargs: {
        "expense_type": ExpenseTypeFactory(**{"title": "Expense Type", **kwargs})
    },
)
SAVING = Kind(
    factory=SavingPlanFactory,
    model=SavingPlan,
    tab="plans:tab_savings",
    new="plans:saving_new",
    update="plans:saving_update",
    delete="plans:saving_delete",
    own_kwargs=lambda plan: {"saving_type_id": plan.saving_type.pk},
    owner=lambda **kwargs: {
        "saving_type": SavingTypeFactory(title="Saving Type", **kwargs)
    },
)
DAY = Kind(
    factory=DayPlanFactory,
    model=DayPlan,
    tab="plans:tab_day",
    new="plans:day_new",
    update="plans:day_update",
    delete="plans:day_delete",
    own_kwargs=lambda plan: {},
    owner=lambda **kwargs: {},
)
NECESSARY = Kind(
    factory=NecessaryPlanFactory,
    model=NecessaryPlan,
    tab="plans:tab_expenses",
    new="plans:necessary_new",
    update="plans:necessary_update",
    delete="plans:necessary_delete",
    own_kwargs=lambda plan: {
        "expense_type_id": plan.expense_type.pk,
        "title": plan.title,
    },
    owner=lambda **kwargs: {
        "expense_type": ExpenseTypeFactory(**{"title": "Expense Type", **kwargs})
    },
)


def _form_values(owned):
    return {field: row.pk for field, row in owned.items()}


def _rendered_year(content):
    return re.search(r'<input type="text" name="year" value="(\d+)"', content).group(1)


def _rendered_months(content):
    inputs = re.findall(r'<input type="text" name="(\w+)"( value="([^"]*)")?', content)
    return {name: value for name, _, value in inputs if name in MONTHS and value}


def _select(content, field):
    return content.split(f'<select name="{field}"')[1].split("</select>")[0]


def _rendered_selected(content, field):
    select = _select(content, field)
    return re.search(r"<option [^>]*selected>([^<]*)</option>", select).group(1)


def _between(content, start_id, end_id=""):
    start = content.index(f'id="{start_id}"')
    end = len(content)
    if end_id:
        end = content.index(f'id="{end_id}"')

    return content[start:end]


def _panel(content, panel_id):
    section = _between(content, panel_id)
    return section[: section.index("</section>")]


def _row_titles(table):
    return re.findall(r"<tr[^>]*>\s*<td>\s*(.*?)\s*</td>", table)


def _month_cells(table, figure):
    return re.findall(
        rf'<td {hook("main__figure")} data-cell="[^"]*">{figure}</td>', table
    )


def _assert_reload_triggered(response):
    assert _trigger(response) == {"reload": {}}


def test_index_not_logged(client):
    url = reverse("plans:index")
    response = client.get(url)

    assert (response.status_code, response.url) == (302, f"/login/?next={url}")


def test_index_opens_the_day_tab(client_logged):
    content = client_logged.get(reverse("plans:index")).content.decode()

    assert re.search(
        rf"<div {hook('paper-skin')} x-data=\"{{ tab: 'day' }}\">", content
    )


@pytest.mark.parametrize(
    "headers, page",
    [
        pytest.param({}, True, id="page"),
        pytest.param({"HX-Request": "true"}, False, id="fragment"),
    ],
)
def test_a_tab_url_returns_the_page_plainly_and_the_fragment_to_htmx(
    client_logged, headers, page
):
    content = client_logged.get("/plans/incomes/", headers=headers).content.decode()

    drawn = {
        "subnav": bool(re.search(rf"<nav {hook('subnav')}>", content)),
        "paper bundle": (
            '<link rel="stylesheet" href="/static/css/paper.min.css">' in content
        ),
        "paper skin": bool(re.search(rf"<div {hook('paper-skin')} x-data=", content)),
        "quick-add": bool(re.search(rf"<div {hook('quick-add')}", content)),
        "any quick-add mark": bool(re.search(r'class="[^"]*\bquick-add', content)),
    }
    assert drawn == dict.fromkeys(drawn, page)
    # the fragment opens with its title, after the template's comment, for htmx to
    # swap in; the page opens with its doctype
    assert (
        bool(re.search(r"^<!--[^>]*-->\s*<title>Planai \| Pajamos</title>", content))
        is not page
    )


@pytest.mark.parametrize(
    ("url_name", "title"),
    [
        ("plans:tab_incomes", "Planai | Pajamos"),
        ("plans:tab_expenses", "Planai | Išlaidos"),
        ("plans:tab_savings", "Planai | Taupymas"),
        ("plans:tab_day", "Planai | Suma dienai"),
    ],
    ids=["incomes", "expenses", "savings", "day"],
)
def test_browser_title_names_the_open_tab(client_logged, url_name, title):
    content = client_logged.get(reverse(url_name)).content.decode()

    assert f"<title>{title}</title>" in content


@pytest.mark.parametrize(
    "headers", [{"HX-Request": "true"}, {}], ids=["fragment", "page"]
)
def test_only_the_open_tab_reloads_on_a_saved_plan(client_logged, headers):
    content = client_logged.get("/plans/savings/", headers=headers).content.decode()

    listener = (
        'hx-get="/plans/savings/" hx-target="#tab_content" '
        'hx-trigger="reload from:body"'
    )
    assert listener in content
    assert content.count("reload from:body") == 1


@pytest.mark.parametrize("tab", TABS, ids=lambda tab: tab.name)
def test_a_tab_fragment_carries_only_its_own_table_panels(client_logged, tab):
    content = client_logged.get(
        tab.url, headers={"HX-Request": "true"}
    ).content.decode()

    panels = re.findall(
        r'<section class="([^"]*)" id="([^"]*)">\s*'
        rf"<h2 {hook('panel__title')}>([^<]*?)(?: <span|</h2>)",
        content,
    )
    assert [
        (hooks_of(classes, "panel", "panel--table"), panel_id, title)
        for classes, panel_id, title in panels
    ] == [
        (("panel", "panel--table"), panel_id, title)
        for panel_id, title in TAB_PANELS[tab.name]
    ]


@pytest.mark.parametrize(
    "tab_name, panel_id",
    [(tab, panel) for tab, panels in PLANS_TABLE_PANELS.items() for panel in panels],
)
def test_an_empty_plans_table_names_the_plan_year(
    client_logged, main_user, tab_name, panel_id
):
    content = client_logged.get(
        TABS[tab_name].url, headers={"HX-Request": "true"}
    ).content.decode()

    assert re.search(
        rf'<td colspan="\d+">{main_user.year} metais įrašų nėra\.\s*</td>',
        _panel(content, panel_id),
    )


def test_nav_offers_every_tab(client_logged):
    content = client_logged.get(reverse("plans:index")).content.decode()

    assert nav_tabs(content) == [
        ("incomes", reverse("plans:tab_incomes")),
        ("expenses", reverse("plans:tab_expenses")),
        ("savings", reverse("plans:tab_savings")),
        ("day", reverse("plans:tab_day")),
    ]


@pytest.mark.parametrize(
    "factory, url, labels",
    [
        (IncomePlanFactory, "plans:tab_incomes", ["Per metus", "Mėnesio mediana"]),
        (
            SavingPlanFactory,
            "plans:tab_savings",
            ["Per metus", "Planuotų pajamų dalis", "Per mėnesį"],
        ),
        (
            ExpensePlanFactory,
            "plans:tab_expenses",
            ["Per metus", "Būtinos", "Kasdienės", "Per mėnesį"],
        ),
    ],
    ids=["incomes", "savings", "expenses"],
)
def test_tab_renders_its_cards_in_lithuanian(factory, url, labels, client_logged):
    factory(price=1000)

    content = client_logged.get(reverse(url)).content.decode()

    assert list(stat_card_values(content)) == labels


def test_quick_add_offers_its_pills(client_logged):
    content = client_logged.get(reverse("plans:index")).content.decode()

    pills = [
        ("expenses", "plans:expense_new", "Pridėti išlaidų planą"),
        ("expenses", "plans:necessary_new", "Pridėti būtinų išlaidų planą"),
        ("incomes", "plans:income_new", "Pridėti pajamų planą"),
        ("savings", "plans:saving_new", "Pridėti taupymo planą"),
        ("day", "plans:day_new", "Pridėti dienos planą"),
        ("", "plans:copy", "Kopijuoti planus"),
    ]
    assert quick_add_pills(content) == [
        ("button", tab, f'hx-get="{reverse(name)}"', label)
        for tab, name, label in pills
    ]


def test_the_expenses_tab_orders_necessary_extra_necessary_then_everyday(
    client_logged,
):
    content = client_logged.get(reverse("plans:tab_expenses")).content.decode()

    positions = [
        content.index(f'id="{panel}"')
        for panel in (
            "necessary-expense-plans",
            "necessary-plans",
            "everyday-expense-plans",
        )
    ]
    assert positions == sorted(positions)


def test_the_expenses_tab_splits_the_expense_plans_by_necessity(client_logged):
    ExpensePlanFactory(expense_type=ExpenseTypeFactory(title="Būstas", necessary=True))
    ExpensePlanFactory(expense_type=ExpenseTypeFactory(title="Maistas"))

    content = client_logged.get(reverse("plans:tab_expenses")).content.decode()

    necessary = _between(content, "necessary-expense-plans", "necessary-plans")
    everyday = _between(content, "everyday-expense-plans")
    assert _row_titles(necessary) == ["Būstas"]
    assert _row_titles(everyday) == ["Maistas"]


def test_the_necessary_expenses_panel_explains_where_necessity_is_set(client_logged):
    content = client_logged.get(reverse("plans:tab_expenses")).content.decode()

    panel = content[content.index('id="necessary-expense-plans"') :]
    panel = panel[: panel.index("</h2>")]
    assert re.search(
        element("span", "panel__hint")
        + r'[^>]* data-tip="Išlaidų tipai, pažymėti kaip'
        + r' būtini[^"]*"[^>]*>'
        + element("i", "bi-question-circle")
        + r"[^>]*></i></span>",
        panel,
    )


@pytest.mark.parametrize(
    "kind, titles, url",
    [
        pytest.param(
            INCOME,
            "AB",
            "/plans/incomes/{action}/1999/{plan.income_type.pk}/",
            id="income",
        ),
        pytest.param(
            EXPENSE,
            "AB",
            "/plans/expenses/{action}/1999/{plan.expense_type.pk}/",
            id="expense",
        ),
        # Savings' owner names its own type, so one row
        pytest.param(
            SAVING,
            "",
            "/plans/savings/{action}/1999/{plan.saving_type.pk}/",
            id="saving",
        ),
        pytest.param(DAY, "", "/plans/day/{action}/1999/", id="day"),  # one row a year
        pytest.param(
            NECESSARY,
            "AB",
            "/plans/necessary/{action}/1999/{plan.expense_type.pk}/other/",
            id="necessary",
        ),
    ],
)
def test_a_plan_row_opens_its_update_form_and_links_its_edit_and_delete(
    client_logged, kind, titles, url
):
    owners = [kind.owner(title=title) for title in titles] or [kind.owner()]
    plans = [kind.factory(**owner) for owner in owners]

    content = client_logged.get(reverse(kind.tab)).content.decode("utf-8")

    rows = re.findall(
        rf"{row_start(ANY_URL)}>"
        rf'.*?<td {hook("edit-col")}>\s*<a role="button" hx-get="([^"]*)"'
        rf'.*?<td {hook("delete-col")}>\s*<a role="button" hx-get="([^"]*)"',
        content,
        re.DOTALL,
    )
    expected = []
    for plan in plans:
        update = url.format(action="update", plan=plan)
        expected.append((update, update, url.format(action="delete", plan=plan)))
    assert rows == expected


ALL_KINDS = [
    pytest.param(INCOME, id="income"),
    pytest.param(EXPENSE, id="expense"),
    pytest.param(SAVING, id="saving"),
    pytest.param(DAY, id="day"),
    pytest.param(NECESSARY, id="necessary"),
]


def _new_url(kind):
    return reverse(kind.new)


def _update_url_of_a_saved_plan(kind):
    obj = kind.factory(year=1998)
    return reverse(kind.update, kwargs={"year": 1998, **kind.own_kwargs(obj)})


@pytest.mark.parametrize(
    "form_url",
    [
        pytest.param(_new_url, id="new"),
        pytest.param(_update_url_of_a_saved_plan, id="update"),
    ],
)
@pytest.mark.parametrize("kind", ALL_KINDS)
def test_plan_form_loads_posting_to_its_own_url(
    client_logged, main_user, kind, form_url
):
    main_user.year = 1998
    main_user.save()
    url = form_url(kind)
    response = client_logged.get(url)
    actual = response.content.decode()

    assert response.status_code == 200
    assert form_posts_to(actual, "generic-form", url)
    assert re.search(element("div", "plans-form"), actual)
    assert '<input type="text" name="year" value="1998"' in actual


SAVE_RESPONSES = [
    pytest.param({}, 302, {}, id="plain"),
    pytest.param({"HTTP_HX_REQUEST": "true"}, 204, {"reload": {}}, id="htmx"),
]


def _trigger(response):
    return json.loads(response.headers.get("HX-Trigger", "{}"))


@pytest.mark.parametrize("headers, status, trigger", SAVE_RESPONSES)
@pytest.mark.parametrize(
    "kind, own_data, january, price",
    [
        pytest.param(INCOME, {}, 0.01, 1, id="income_new"),
        pytest.param(EXPENSE, {}, 0.01, 1, id="expense_new"),
        pytest.param(SAVING, {}, 0.01, 1, id="saving_new"),
        pytest.param(DAY, {}, 0.05, 5, id="day_new"),
        pytest.param(NECESSARY, {"title": "ABCD"}, 0.66, 66, id="necessary_new"),
    ],
)
def test_plan_new(
    client_logged, main_user, kind, own_data, january, price, headers, status, trigger
):
    owned = kind.owner()
    data = {
        "year": "1999",
        "january": january,
        **_form_values(owned),
        **own_data,
    }

    response = client_logged.post(reverse(kind.new), data, **headers)
    actual = kind.model.objects.get()

    assert (response.status_code, _trigger(response)) == (status, trigger)
    assert actual.journal == main_user.journal
    assert actual.year == 1999
    assert actual.month == 1
    assert actual.price == price
    expected = {**owned, **own_data}
    assert {field: getattr(actual, field) for field in expected} == expected


@pytest.mark.parametrize(
    "kind, own_data, error_fields",
    [
        pytest.param(
            INCOME,
            {"income_type": 0},
            [
                ("year", "Įveskite pilną skaičių."),
                (
                    "income_type",
                    "Pasirinkite tinkamą reikšmę. Parinkta reikšmė nėra galima.",
                ),
            ],
            id="income_new_invalid_data",
        ),
        pytest.param(
            EXPENSE,
            {"expense_type": 0},
            [
                ("year", "Įveskite pilną skaičių."),
                (
                    "expense_type",
                    "Pasirinkite tinkamą reikšmę. Parinkta reikšmė nėra galima.",
                ),
            ],
            id="expense_new_invalid_data",
        ),
        pytest.param(
            SAVING,
            {"saving_type": 0},
            [
                ("year", "Įveskite pilną skaičių."),
                (
                    "saving_type",
                    "Pasirinkite tinkamą reikšmę. Parinkta reikšmė nėra galima.",
                ),
            ],
            id="saving_new_invalid_data",
        ),
        pytest.param(
            DAY, {}, [("year", "Įveskite pilną skaičių.")], id="day_invalid_data"
        ),
        pytest.param(
            NECESSARY,
            {"title": ""},
            [
                ("year", "Įveskite pilną skaičių."),
                ("expense_type", "Šis laukas yra privalomas."),
                ("title", "Šis laukas yra privalomas."),
            ],
            id="necessary_invalid_data",
        ),
    ],
)
def test_plan_new_invalid_data(client_logged, kind, own_data, error_fields):
    data = {"year": "x", "january": 999, **own_data}

    content = client_logged.post(reverse(kind.new), data).content.decode()

    assert field_errors(content) == error_fields


@pytest.mark.parametrize(
    "kind, plan_kwargs, selected, months",
    [
        pytest.param(
            INCOME,
            {},
            {"income_type": "Income Type"},
            {"january": "0.01"},
            id="income_load_update_form_field_values",
        ),
        pytest.param(
            EXPENSE,
            {},
            {"expense_type": "Expense Type"},
            {"january": "0.01"},
            id="expense_load_update_form_field_values",
        ),
        pytest.param(
            SAVING,
            {},
            {"saving_type": "Saving Type"},
            {"january": "0.01"},
            id="saving_load_update_form_field_values",
        ),
        pytest.param(
            DAY,
            {"month": 1, "price": 5},
            {},
            {"january": "0.05"},
            id="day_load_update_form_field_values",
        ),
        pytest.param(
            NECESSARY,
            {"title": "ABCD", "month": 11, "price": 1001},
            {},
            {"november": "10.01"},
            id="necessary_load_update_form_field_values",
        ),
    ],
)
def test_plan_load_update_form_field_values(
    client_logged, kind, plan_kwargs, selected, months
):
    obj = kind.factory(year=1999, **kind.owner(), **plan_kwargs)

    url = reverse(kind.update, kwargs={"year": 1999, **kind.own_kwargs(obj)})
    content = client_logged.get(url).content.decode()

    assert _rendered_year(content) == "1999"
    assert {field: _rendered_selected(content, field) for field in selected} == selected
    assert _rendered_months(content) == months


@pytest.mark.parametrize("headers, status, trigger", SAVE_RESPONSES)
@pytest.mark.parametrize(
    "january, price", [pytest.param(0.05, 5, id="5"), pytest.param(9.99, 999, id="999")]
)
@pytest.mark.parametrize(
    "kind, own_data",
    [
        pytest.param(INCOME, {}, id="income_update"),
        pytest.param(EXPENSE, {}, id="expense_update"),
        pytest.param(SAVING, {}, id="saving_update"),
        pytest.param(DAY, {}, id="day_update"),
        pytest.param(NECESSARY, {"title": "ABCD"}, id="necessary_update"),
    ],
)
def test_plan_update(
    client_logged, kind, own_data, january, price, headers, status, trigger
):
    owned = kind.owner()
    obj = kind.factory(year=1999, month=1, price=1000, **owned, **own_data)

    data = {"year": "1999", "january": january, **_form_values(owned), **own_data}
    url = reverse(kind.update, kwargs={"year": 1999, **kind.own_kwargs(obj)})
    response = client_logged.post(url, data, **headers)
    # one row of the month: the save updated it, added none
    actual = kind.model.objects.get(year=1999, month=1, **owned)

    assert (response.status_code, _trigger(response)) == (status, trigger)
    assert (actual.pk, actual.price) == (obj.pk, price)


@pytest.mark.parametrize(
    "kind, panel, price, text",
    [
        pytest.param(
            INCOME,
            "income-plans",
            2,
            "0,02",
            id="income_tab_price_converted_in_template",
        ),
        pytest.param(
            DAY, "day-plans", 5, "0,05", id="day_tab_price_converted_in_template"
        ),
        pytest.param(INCOME, "income-plans", 0, "0,00", id="a_zero_month_reads_cents"),
    ],
)
def test_plan_tab_price_converted_in_template(client_logged, kind, panel, price, text):
    owned = kind.owner()
    for month in range(1, 13):
        kind.factory(month=month, price=price, **owned)

    content = client_logged.get(reverse(kind.tab)).content.decode()
    assert len(_month_cells(_panel(content, panel), text)) == 12


@pytest.mark.parametrize(
    "kind",
    [
        pytest.param(INCOME, id="incomes_delete"),
        pytest.param(EXPENSE, id="expenses_delete"),
        pytest.param(SAVING, id="saving_delete"),
        pytest.param(DAY, id="day_delete"),
        pytest.param(NECESSARY, id="necessary_delete"),
    ],
)
def test_plan_delete(client_logged, kind):
    owned = kind.owner()
    obj = kind.factory(year=1999, month=1, **owned)
    kind.factory(year=1999, month=2, **owned)
    kind.factory(year=2026, month=2, **owned)

    url = reverse(kind.delete, kwargs={"year": 1999, **kind.own_kwargs(obj)})
    client_logged.post(url, follow=True)

    assert kind.model.objects.all().count() == 1
    assert kind.model.objects.first().year == 2026


@pytest.mark.parametrize(
    "kind",
    [
        pytest.param(INCOME, id="incomes_delete_returns_htmx_response"),
        pytest.param(EXPENSE, id="expenses_delete_returns_htmx_response"),
        pytest.param(SAVING, id="saving_delete_returns_htmx_response"),
        pytest.param(DAY, id="day_delete_returns_htmx_response"),
        pytest.param(NECESSARY, id="necessary_delete_returns_htmx_response"),
    ],
)
def test_plan_delete_returns_htmx_response(client_logged, kind):
    obj = kind.factory(year=1999, month=1, **kind.owner())

    url = reverse(kind.delete, kwargs={"year": 1999, **kind.own_kwargs(obj)})
    response = client_logged.post(url)

    assert kind.model.objects.count() == 0
    assert response.status_code == 204
    _assert_reload_triggered(response)


@pytest.mark.parametrize(
    "kind, own_data, message",
    [
        pytest.param(
            INCOME,
            {},
            "1999 metai su 'Income Type'  jau turi tikslą.",
            id="income_new_prevents_duplicate_category_in_same_year",
        ),
        pytest.param(
            EXPENSE,
            {},
            "1999 metai su 'Expense Type'  jau turi tikslą.",
            id="expense_new_prevents_duplicate_category_in_same_year",
        ),
        pytest.param(
            SAVING,
            {},
            "1999 metai su 'Saving Type'  jau turi tikslą.",
            id="saving_new_prevents_duplicate_category_in_same_year",
        ),
        pytest.param(
            DAY,
            {},
            "1999 metai jau turi tikslą.",
            id="day_new_prevents_duplicate_category_in_same_year",
        ),
        pytest.param(
            NECESSARY,
            {"title": "XXX"},
            "1999 metai su 'Expense Type ir XXX'  jau turi tikslą.",
            id="necessary_new_prevents_duplicate_category_in_same_year",
        ),
    ],
)
def test_plan_new_prevents_duplicate_category_in_same_year(
    client_logged, kind, own_data, message
):
    owned = kind.owner()
    kind.factory(year=1999, month=1, **owned, **own_data)

    data = {"year": "1999", "january": 9.99, **_form_values(owned), **own_data}

    content = client_logged.post(reverse(kind.new), data).content.decode()

    assert re.search(
        element("div", "alert", "alert-danger")
        + rf"[^>]*>\s*<strong>{re.escape(escape(message))}</strong>",
        content,
    )


@pytest.mark.parametrize(
    "kind",
    [
        pytest.param(INCOME, id="incomes_delete_load_form"),
        pytest.param(EXPENSE, id="expenses_delete_load_form"),
        pytest.param(SAVING, id="saving_delete_load_form"),
        pytest.param(DAY, id="day_delete_load_form"),
        pytest.param(NECESSARY, id="necessary_delete_load_form"),
    ],
)
def test_plan_delete_load_form(client_logged, kind):
    obj = kind.factory(year=1999)

    url = reverse(kind.delete, kwargs={"year": 1999, **kind.own_kwargs(obj)})
    response = client_logged.get(url)
    actual = response.content.decode("utf-8")

    assert form_posts_to(actual, "delete-form", url)
    assert re.search(
        rf"<div {hook('modal-body')}>\s*<p>\s*Ar tikrai norite ištrinti: "
        rf"<strong>{obj}</strong>\?",
        actual,
    )


def _other_journal_plan(kind, second_user):
    journal = second_user.journal
    return kind.factory(
        journal=journal, month=1, price=666, **kind.owner(journal=journal)
    )


def _other_journal_url(kind, name, second_user):
    obj = _other_journal_plan(kind, second_user)
    return reverse(name, kwargs={"year": 1999, **kind.own_kwargs(obj)})


@pytest.mark.parametrize(
    "url_name_of",
    [
        pytest.param(lambda kind: kind.update, id="update"),
        pytest.param(lambda kind: kind.delete, id="delete"),
    ],
)
@pytest.mark.parametrize("kind", ALL_KINDS)
def test_plan_form_of_another_journal_is_not_found(
    client_logged, second_user, kind, url_name_of
):
    url = _other_journal_url(kind, url_name_of(kind), second_user)

    response = client_logged.get(url)

    assert response.status_code == 404


@pytest.mark.parametrize("kind", ALL_KINDS)
def test_plan_delete_other_journal_post_form(client_logged, second_user, kind):
    url = _other_journal_url(kind, kind.delete, second_user)

    response = client_logged.post(url)

    assert response.status_code == 404
    assert kind.model.objects.all().count() == 1


@time_machine.travel("2026-09-15")
def test_day_tab_cards_read_the_current_month_in_the_selected_plan_year(
    client_logged, main_user
):
    main_user.year = 2027
    main_user.save()
    DayPlanFactory(year=2026, month=9, price=9900)
    DayPlanFactory(year=2027, month=8, price=5000)
    DayPlanFactory(year=2027, month=9, price=3000)
    for month in range(1, 13):
        IncomePlanFactory(year=2027, month=month, price=90_000)
    SavingPlanFactory(year=2027, month=9, price=30_000)

    content = client_logged.get(reverse("plans:tab_day")).content.decode()

    assert _card_figure(content, "Suma dienai šį mėnesį") == "20,00"
    assert _card_figure(content, "Dienos planas šį mėnesį") == "30,00"


def _card_figure(content, title):
    card = re.split(rf"<div {hook('trend-card__label')}>{title}</div>", content)[1]
    return re.search(
        rf'<span {hook("trend-card__figure")} title="[^"]*">([^<]*)<', card
    ).group(1)


def test_day_tab_calculations_shows_the_chain_labels_not_the_old_numbering(
    client_logged,
):
    url = reverse("plans:tab_day")
    response = client_logged.get(url)
    content = response.content.decode("utf-8")
    actual = _between(content, "calculations-spend")
    labels = re.findall(
        rf"<h2 {hook('panel__title')}>([^<]*)<|<tr[^>]*>\s*<td>([^<]*)<", actual
    )

    assert ["".join(label) for label in labels] == [
        "Kiek galiu išleisti per dieną",
        "Pajamos",
        "Būtinos išlaidos ir taupymas",
        "Būtinos išlaidos",
        "Papildomos būtinos išlaidos",
        "Taupymas",
        "Laisvi pinigai",
        "Suma dienai",
        "Dienos planas",
        "Likutis",
        "Patikra: ar telpa išlaidų planai",
        "Kasdienės išlaidos pagal planą",
        "Visos išlaidos",
        "Lieka po išlaidų planų",
    ]
    assert re.findall(
        rf"<tr[^>]*>\s*<td>[^<]*<span {hook('calculations-table__words')}>([^<]*)</span>",
        actual,
    ) == [
        "mėnesio pajamų planų mediana",
        "= būtinos + papildomos + taupymas",
        "būtinų rūšių išlaidų planai",
        "= Pajamos − Būtinos išlaidos ir taupymas",
        "= Laisvi pinigai ÷ dienų mėnesyje",
        "jūsų Suma dienai lentelėje",
        "= Laisvi pinigai − Dienos planas × dienų",
        "ne būtinų rūšių išlaidų planai",
        "= Būtinos išlaidos ir taupymas + Kasdienės išlaidos",
        "= Pajamos − Visos išlaidos",
    ]
    assert "1. Pajamos" not in actual
    assert "iš lentelių viršuje" not in actual
    assert not re.search(rf"<h2 {hook('panel__title')}>Skaičiavimai</h2>", content)
    assert ">Pajamos − visos išlaidos<" not in content


def test_day_tab_calculations_renders_two_panels_each_with_its_own_header(
    client_logged,
):
    url = reverse("plans:tab_day")
    response = client_logged.get(url)
    content = response.content.decode("utf-8")

    spend = _between(content, "calculations-spend", "calculations-check")
    check = _between(content, "calculations-check")

    assert (spend.count("<thead"), check.count("<thead")) == (1, 1)


def test_day_tab_calculations_draw_an_empty_month_blank(client_logged):
    content = client_logged.get(reverse("plans:tab_day")).content.decode("utf-8")

    spend = _between(content, "calculations-spend", "calculations-check")

    assert re.search(rf'<td {hook("main__figure")} data-cell="empty">', spend)


def _first_month_cell(content, label):
    row = rf"<tr[^>]*>\s*<td>{label}(?:<span[^>]*>.*?</span>)?</td>\s*"
    return re.search(row + r"<td[^>]*>([^<]*)</td>", content).group(1)


def test_day_tab_calculations_breakdown_rows_are_parts_that_read_the_plans(
    client_logged,
):
    ExpensePlanFactory(
        price=10_000, expense_type=ExpenseTypeFactory(title="N", necessary=True)
    )
    NecessaryPlanFactory(price=5_000)
    SavingPlanFactory(price=3_000)

    content = client_logged.get(reverse("plans:tab_day")).content.decode()

    assert _first_month_cell(content, "Būtinos išlaidos") == "100,00"
    assert _first_month_cell(content, "Papildomos būtinos išlaidos") == "50,00"
    assert _first_month_cell(content, "Taupymas") == "30,00"
    # the parts of their sum, each under it as its part
    assert re.findall(
        rf"<tr {hook('calculations-table__part')}>\s*<td>([^<]*)<", content
    ) == ["Būtinos išlaidos", "Papildomos būtinos išlaidos", "Taupymas"]


QUARTERS = [
    (("month-table__quarter",), ' colspan="3"', quarter)
    for quarter in ["I ketv.", "II ketv.", "III ketv.", "IV ketv."]
]
BAND_HOOKS = ("month-table__quarter", "edit-col", "delete-col")


def _band_cell(attrs, text):
    """(hooks, the attributes beside the class, text) of a band's head cell."""
    classes = re.search(r' class="([^"]*)"', attrs)
    rest = re.sub(r' class="[^"]*"', "", attrs)
    return hooks_of(classes[1] if classes else "", *BAND_HOOKS), rest, text


@pytest.mark.parametrize(
    "panel, after",
    [
        pytest.param(
            "day-plans",
            [(("edit-col",), "", ""), (("delete-col",), "", "")],
            id="plans",
        ),
        pytest.param("calculations-spend", [], id="calculations"),
    ],
)
def test_day_tab_tables_head_their_months_with_the_quarter_band(
    client_logged, panel, after
):
    content = client_logged.get(reverse("plans:tab_day")).content.decode()

    head = _panel(content, panel).split("<thead>")[1].split("</thead>")[0]
    band = re.search(r"<tr[^>]*>(.*?)</tr>", head, re.S).group(1)
    actual = [_band_cell(*cell) for cell in re.findall(r"<th([^>]*)>(.*?)</th>", band)]

    assert actual == [((), "", ""), *QUARTERS, *after]


@pytest.mark.parametrize("panel", ["day-plans", "calculations-spend"])
def test_day_tab_marks_the_day_plan_cell_above_the_sum_per_day(client_logged, panel):
    DayPlanFactory(month=1, price=5_000)

    response = client_logged.get(reverse("plans:tab_day"))
    content = response.content.decode("utf-8")

    assert (
        len(re.findall(element("td", "plans-table__over"), _panel(content, panel))) == 1
    )


def test_necessary_new_not_load_other_journal(client_logged, second_user):
    ExpenseTypeFactory(title="AAA")
    ExpenseTypeFactory(journal=second_user.journal, title="XXX")

    url = reverse("plans:necessary_new")
    content = client_logged.get(url).content.decode("utf-8")

    options = re.findall(
        r'<option value="(\d*)"[^>]*>([^<]*)</option>', _select(content, "expense_type")
    )
    assert [title for pk, title in options if pk] == ["AAA"]


def test_copy_load_form(client_logged):
    url = reverse("plans:copy")

    content = client_logged.get(url).content.decode()

    assert form_posts_to(content, "generic-form", url)
    fields = re.findall(r'<(?:input|select)[^>]* name="(\w+)"', content)
    assert [name for name in fields if name != "csrfmiddlewaretoken"] == [
        "year_from",
        "year_to",
        "income",
        "expense",
        "saving",
        "day",
        "necessary",
    ]


def test_copy_success(main_user, client_logged):
    IncomePlanFactory(year=1999)
    data = {"year_from": "1999", "year_to": "2000", "income": True}

    url = reverse("plans:copy")
    client_logged.post(url, data, follow=True)

    actual = IncomePlanModelService(main_user).year(2000)

    assert [plan.year for plan in actual] == [2000]


def test_copy_fails(client_logged):
    data = {"year_from": "1999", "year_to": "2000", "income": True}

    content = client_logged.post(reverse("plans:copy"), data).content.decode()

    assert re.search(
        rf"<div {hook('invalid-feedback')}>Nėra ką kopijuoti\.</div>", content
    )
    assert not IncomePlan.objects.exists()


def test_copy_year_to_same_as_user_year(main_user, client_logged):
    IncomePlanFactory(year=1999)

    main_user.year = 2000
    main_user.save()

    data = {"year_from": "1999", "year_to": "2000", "income": True}

    url = reverse("plans:copy")
    response = client_logged.post(url, data)

    _assert_reload_triggered(response)


def _income_plans(numbers):
    for i in numbers:
        IncomePlanFactory(income_type=IncomeTypeFactory(title=f"I{i}"))


def _expense_plans(numbers):
    for i in numbers:
        ExpensePlanFactory(expense_type=ExpenseTypeFactory(title=f"E{i}"))


def _necessary_plans(numbers):
    for i in numbers:
        NecessaryPlanFactory(expense_type=ExpenseTypeFactory(title=f"N{i}"))


def _saving_plans(numbers):
    for i in numbers:
        SavingPlanFactory(saving_type=SavingTypeFactory(title=f"S{i}"))


def _day_plans(numbers):
    for i in numbers:
        DayPlanFactory(month=i + 1)


def _plans_of_every_type(numbers):
    _income_plans(numbers)
    _expense_plans(numbers)
    _necessary_plans(numbers)
    _saving_plans(numbers)


@pytest.mark.parametrize(
    "tab_name, build",
    [
        pytest.param("incomes", _income_plans, id="incomes_tab_plans"),
        pytest.param("expenses", _expense_plans, id="expenses_tab_expense_plans"),
        pytest.param("expenses", _necessary_plans, id="expenses_tab_necessary_plans"),
        pytest.param("savings", _saving_plans, id="savings_tab_plans"),
        pytest.param("day", _plans_of_every_type, id="day_tab_plan_types"),
        pytest.param("day", _day_plans, id="day_tab_plans"),
    ],
)
def test_tab_query_count_does_not_grow_with_the_plans(client_logged, tab_name, build):
    url = TABS[tab_name].url

    def load_tab():
        client_logged.get(url, headers={"HX-Request": "true"})

    build(range(2))
    two = count_queries(load_tab)

    build(range(2, 6))
    six = count_queries(load_tab)

    assert six == two


@pytest.mark.parametrize(
    "table", ["plans_incomeplan", "plans_savingplan", "plans_dayplan"]
)
def test_expenses_tab_reads_no_income_saving_or_day_plans(client_logged, table):
    tab = TABS["expenses"]
    ExpensePlanFactory()
    NecessaryPlanFactory()

    with CaptureQueriesContext(connection) as queries:
        client_logged.get(tab.url, headers={"HX-Request": "true"})

    sql = " ".join(query["sql"] for query in queries.captured_queries)
    assert table not in sql


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            lambda rf, u: view_for(rf, u, views.TabIncomes).get_context_data(),
            id="tab_incomes",
        ),
        pytest.param(
            lambda rf, u: view_for(rf, u, views.TabDay).plan_data(), id="plan_data"
        ),
        pytest.param(
            lambda rf, u: forms.DayPlanForm(user=u, today=date(1999, 1, 1)),
            id="plan_form",
        ),
    ],
)
def test_a_user_with_no_year_raises(rf, main_user, call):
    main_user.year = None

    with pytest.raises(ValueError, match="has no year"):
        call(rf, main_user)
