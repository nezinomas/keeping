import json
import re
from collections.abc import Callable
from datetime import date
from typing import NamedTuple

import pytest
import time_machine
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import escape

from ...core.lib.money_cells import NOTHING
from ...core.tests.utils import (
    FIGURE_STATE,
    INVALID_CHOICE,
    PAPER_PARTS,
    REQUIRED,
    acts_both_ways,
    both_ways,
    count_queries,
    delete_question,
    element,
    field_errors,
    flat_figure_cells,
    form_posts_to,
    hook,
    hooks_of,
    lead_link,
    nav_tabs,
    paper_page_parts,
    quick_add_pills,
    select_year,
    split_class,
    stat_card_figures,
    stat_card_values,
    view_for,
)
from ...expenses.tests.factories import ExpenseTypeFactory
from ...incomes.tests.factories import IncomeTypeFactory
from ...savings.tests.factories import SavingTypeFactory
from .. import forms, views
from ..tabs import TABS
from .factories import (
    MONTHS,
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
        "saving_type": SavingTypeFactory(**{"title": "Saving Type", **kwargs})
    },
)
CLOSED_SAVING = SAVING._replace(
    owner=lambda **kwargs: SAVING.owner(closed=1998, **kwargs)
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
RENT = NECESSARY._replace(
    owner=lambda **kwargs: {**NECESSARY.owner(**kwargs), "title": "Rent"}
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
    return "".join(re.findall(r"<option [^>]*selected>([^<]*)</option>", select))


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
    return re.findall(rf"<tr[^>]*>\s*{lead_link('')}", table)


def _month_cells(table, figure):
    return re.findall(
        rf'<td {hook("main__figure")} data-cell="[^"]*">{figure}</td>',
        flat_figure_cells(table),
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

    classes = [
        name
        for names in re.findall(r'\sclass="([^"]*)"', content)
        for name in names.split()
    ]
    # the fragment opens with its title, after the template's comment, for htmx to
    # swap in; the page opens with its doctype
    assert {
        **paper_page_parts(content),
        "paper skin": bool(re.search(rf"<div {hook('paper-skin')} x-data=", content)),
        "any quick-add mark": any(name.startswith("quick-add") for name in classes),
        "opens with no title of its own": not re.search(
            r"^<!--[^>]*-->\s*<title>Planai \| Pajamos</title>", content
        ),
    } == {
        **dict.fromkeys(PAPER_PARTS, page),
        # the plans tables pin no headers
        "sticky headers": False,
        "paper skin": page,
        "any quick-add mark": page,
        "opens with no title of its own": page,
    }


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
    select_year(main_user, 1998)
    content = client_logged.get(
        TABS[tab_name].url, headers={"HX-Request": "true"}
    ).content.decode()

    assert re.search(
        r'<td colspan="\d+">1998 metais įrašų nėra\.\s*</td>',
        _panel(content, panel_id),
    )


def test_nav_offers_every_tab(client_logged):
    content = client_logged.get(reverse("plans:index")).content.decode()

    assert nav_tabs(content) == [
        ("incomes", reverse("plans:tab_incomes"), "Pajamos"),
        ("expenses", reverse("plans:tab_expenses"), "Išlaidos"),
        ("savings", reverse("plans:tab_savings"), "Taupymas"),
        ("day", reverse("plans:tab_day"), "Suma dienai"),
    ]


@pytest.mark.parametrize(
    "kind, cards",
    [
        pytest.param(
            INCOME, [("Per metus", "1.200"), ("Mėnesio mediana", "0")], id="incomes"
        ),
        pytest.param(
            EXPENSE,
            [
                ("Per metus", "1.200"),
                ("Būtinos", "&mdash;"),
                ("Kasdienės", "1.200"),
                ("Per mėnesį", "100"),
            ],
            id="expenses",
        ),
        pytest.param(
            SAVING,
            [
                ("Per metus", "1.200"),
                ("Planuotų pajamų dalis", "&mdash;"),
                ("Per mėnesį", "100"),
            ],
            id="savings",
        ),
    ],
)
def test_tab_renders_its_cards_in_lithuanian(client_logged, main_user, kind, cards):
    select_year(main_user, 1999)
    kind.factory(year=1999, price=120_000)

    content = client_logged.get(reverse(kind.tab)).content.decode()

    assert list(stat_card_figures(content).items()) == cards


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
        # one row a year
        pytest.param(DAY, "", "/plans/day/{action}/1999/", id="day"),
        pytest.param(
            RENT,
            "AB",
            "/plans/necessary/{action}/1999/{plan.expense_type.pk}/Rent/",
            id="necessary",
        ),
    ],
)
def test_a_plan_rows_first_cell_opens_its_own_forms(
    client_logged, main_user, kind, titles, url
):
    select_year(main_user, 1999)
    owners = [kind.owner(title=title) for title in titles] or [kind.owner()]
    plans = [kind.factory(year=1999, **owner) for owner in owners]

    content = client_logged.get(reverse(kind.tab)).content.decode("utf-8")

    expected = []
    for plan in plans:
        update = url.format(action="update", plan=plan)
        delete = url.format(action="delete", plan=plan)
        expected.append((update, [(update, "Redaguoti"), (delete, "Trinti")]))
    assert acts_both_ways(content) == both_ways(expected)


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
    obj = kind.factory(year=2001)
    return reverse(kind.update, kwargs={"year": 2001, **kind.own_kwargs(obj)})


@pytest.mark.parametrize(
    "form_url, year",
    [
        pytest.param(_new_url, "1998", id="new"),
        pytest.param(_update_url_of_a_saved_plan, "2001", id="update"),
    ],
)
@pytest.mark.parametrize("kind", ALL_KINDS)
def test_plan_form_loads_posting_to_its_own_url(
    client_logged, main_user, kind, form_url, year
):
    select_year(main_user, 1998)
    url = form_url(kind)
    actual = client_logged.get(url).content.decode()

    assert form_posts_to(actual, "generic-form") == url
    assert (
        bool(re.search(element("div", "plans-form"), actual)),
        re.findall(r'<input type="(\w+)" name="year" value="([^"]*)"', actual),
    ) == (True, [("text", year)])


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
    "kind, make_data, error_fields",
    [
        *(
            pytest.param(
                kind,
                lambda field=field: {"year": "x", field: 0},
                [("year", "Įveskite pilną skaičių."), (field, INVALID_CHOICE)],
                id=f"{name}_new_invalid_data",
            )
            for kind, field, name in (
                (INCOME, "income_type", "income"),
                (EXPENSE, "expense_type", "expense"),
                (SAVING, "saving_type", "saving"),
            )
        ),
        pytest.param(
            DAY,
            lambda: {"year": "x"},
            [("year", "Įveskite pilną skaičių.")],
            id="day_invalid_data",
        ),
        pytest.param(
            NECESSARY,
            lambda: {"year": "x", "title": ""},
            [
                ("year", "Įveskite pilną skaičių."),
                ("expense_type", REQUIRED),
                ("title", REQUIRED),
            ],
            id="necessary_invalid_data",
        ),
        pytest.param(
            SAVING,
            lambda: {"year": 2005, **_form_values(SAVING.owner(closed=2000))},
            [("saving_type", "Fondas uždarytas 2000.")],
            id="saving_after_its_funds_close_year",
        ),
    ],
)
def test_plan_new_invalid_data(client_logged, main_user, kind, make_data, error_fields):
    select_year(main_user, 1999)
    data = {"january": 9.99, **make_data()}

    content = client_logged.post(reverse(kind.new), data).content.decode()

    assert (field_errors(content), kind.model.objects.count()) == (error_fields, 0)


def _alerts(content):
    return re.findall(
        element("div", "alert", "alert-danger")
        + r"[^>]*>\s*<strong>([^<]*)</strong>\s*</div>",
        content,
    )


def test_a_new_plan_without_a_month_is_refused(client_logged):
    data = {
        "year": 1999,
        **_form_values(INCOME.owner()),
        **dict.fromkeys(MONTHS, ""),
    }

    response = client_logged.post(
        reverse(INCOME.new), data, headers={"HX-Request": "true"}
    )

    alerts = _alerts(response.content.decode())
    assert (_trigger(response), alerts, IncomePlan.objects.count()) == (
        {},
        ["Reikia įvesti bent vieno mėnesio sumą."],
        0,
    )


@pytest.mark.parametrize(
    "kind, plan_kwargs, selected, months",
    [
        pytest.param(
            INCOME,
            {"month": 2, "price": 1234},
            {"income_type": "Income Type"},
            {"february": "12.34"},
            id="income_load_update_form_field_values",
        ),
        pytest.param(
            EXPENSE,
            {"month": 5, "price": 305},
            {"expense_type": "Expense Type"},
            {"may": "3.05"},
            id="expense_load_update_form_field_values",
        ),
        pytest.param(
            SAVING,
            {"month": 8, "price": 4575},
            {"saving_type": "Saving Type"},
            {"august": "45.75"},
            id="saving_load_update_form_field_values",
        ),
        pytest.param(
            CLOSED_SAVING,
            {"month": 10, "price": 6021},
            {"saving_type": "Saving Type"},
            {"october": "60.21"},
            id="saving_of_a_closed_fund_load_update_form_field_values",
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
            {"expense_type": "Expense Type"},
            {"november": "10.01"},
            id="necessary_load_update_form_field_values",
        ),
    ],
)
def test_plan_load_update_form_field_values(
    client_logged, main_user, kind, plan_kwargs, selected, months
):
    select_year(main_user, 1999)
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
        pytest.param(
            INCOME, "income-plans", 0, NOTHING, id="a_zero_month_draws_the_empty_mark"
        ),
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
    response = client_logged.post(url, headers={"HX-Request": "true"})

    assert (
        response.status_code,
        _trigger(response),
        list(kind.model.objects.values_list("year", flat=True)),
    ) == (204, {"reload": {}}, [2026])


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
    kind.factory(year=1999, month=1, price=700, **owned, **own_data)

    data = {"year": "1999", "january": 9.99, **_form_values(owned), **own_data}

    content = client_logged.post(reverse(kind.new), data).content.decode()

    stored = kind.model.objects.values_list("month", "price")
    assert (_alerts(content), list(stored)) == ([escape(message)], [(1, 700)])


@pytest.mark.parametrize(
    "kind, owned_by, extra, shown",
    [
        pytest.param(
            INCOME, "Salary", {}, "1999/Salary", id="incomes_delete_load_form"
        ),
        pytest.param(EXPENSE, "Food", {}, "1999/Food", id="expenses_delete_load_form"),
        pytest.param(SAVING, "Fund", {}, "1999/Fund", id="saving_delete_load_form"),
        pytest.param(DAY, "", {}, "1999", id="day_delete_load_form"),
        pytest.param(
            NECESSARY,
            "Food",
            {"title": "Rent"},
            "1999/Rent",
            id="necessary_delete_load_form",
        ),
    ],
)
def test_plan_delete_load_form(client_logged, kind, owned_by, extra, shown):
    obj = kind.factory(year=1999, **kind.owner(title=owned_by), **extra)

    url = reverse(kind.delete, kwargs={"year": 1999, **kind.own_kwargs(obj)})
    response = client_logged.get(url)
    actual = response.content.decode("utf-8")

    assert form_posts_to(actual, "delete-form") == url
    assert delete_question(actual) == [shown]


def _post_a_sum(client, url):
    return client.post(url, {"year": "1998", "january": 9.99})


@pytest.mark.parametrize(
    "url_name_of, send",
    [
        pytest.param(lambda kind: kind.update, Client.get, id="update"),
        pytest.param(lambda kind: kind.update, _post_a_sum, id="update_posted"),
        pytest.param(lambda kind: kind.delete, Client.get, id="delete"),
        pytest.param(lambda kind: kind.delete, Client.post, id="delete_posted"),
    ],
)
@pytest.mark.parametrize("kind", ALL_KINDS)
def test_plan_form_of_another_journal_is_not_found(
    client_logged, second_user, kind, url_name_of, send
):
    theirs = second_user.journal
    owned = kind.owner(journal=theirs)
    obj = kind.factory(journal=theirs, year=1998, month=1, price=666, **owned)
    url = reverse(url_name_of(kind), kwargs={"year": 1998, **kind.own_kwargs(obj)})

    response = send(client_logged, url)

    stored = kind.model.objects.values_list("journal", "year", "month", "price")
    assert (response.status_code, list(stored)) == (404, [(theirs.pk, 1998, 1, 666)])


@time_machine.travel("2026-09-15")
def test_day_tab_cards_read_this_month_of_the_selected_plan_year(
    client_logged, main_user
):
    select_year(main_user, 2027)
    DayPlanFactory(year=2026, month=9, price=9900)
    DayPlanFactory(year=2027, month=8, price=1000)
    DayPlanFactory(year=2027, month=9, price=3000)
    for month in range(1, 13):
        IncomePlanFactory(year=2027, month=month, price=90_000)
    SavingPlanFactory(year=2027, month=9, price=30_000)

    content = client_logged.get(reverse("plans:tab_day")).content.decode()

    # September's Day plan is over its sum, August's is under, October has no plan
    figures = stat_card_figures(content)
    neutral, high = "trend-card__value--neutral", "trend-card__value--high"
    assert [
        (label, figures[label], split_class(value, neutral, high)[0])
        for label, value in stat_card_values(content).items()
    ] == [
        ("Suma dienai šį mėnesį", "20,0", (neutral,)),
        ("Dienos planas šį mėnesį", "30,0", (high,)),
    ]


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
    assert re.findall(rf"<h2 {hook('panel__title')}>([^<]*)<", content) == [
        "Suma dienai",
        "Kiek galiu išleisti per dieną",
        "Patikra: ar telpa išlaidų planai",
    ]


def test_day_tab_calculations_renders_two_panels_each_with_its_own_header(
    client_logged,
):
    url = reverse("plans:tab_day")
    response = client_logged.get(url)
    content = response.content.decode("utf-8")

    spend = _between(content, "calculations-spend", "calculations-check")
    check = _between(content, "calculations-check")

    assert (spend.count("<thead"), check.count("<thead")) == (1, 1)


# with no plan, every month of the spending table reads 0
def test_day_tab_calculations_draw_an_empty_month_as_the_empty_mark(client_logged):
    content = client_logged.get(reverse("plans:tab_day")).content.decode("utf-8")

    spend = _between(content, "calculations-spend", "calculations-check")

    assert set(re.findall(FIGURE_STATE, flat_figure_cells(spend))) == {
        ("empty", NOTHING)
    }


def _first_month_cell(content, label):
    row = rf"<tr[^>]*>\s*<td>{label}(?:<span[^>]*>.*?</span>)?</td>\s*"
    cells = flat_figure_cells(content)
    return re.search(row + r"<td[^>]*>([^<]*)</td>", cells).group(1)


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
BAND_HOOKS = ("month-table__quarter",)


def _band_cell(attrs, text):
    """(hooks, the attributes beside the class, text) of a band's head cell."""
    return (*split_class(attrs, *BAND_HOOKS), text)


@pytest.mark.parametrize("panel", ["day-plans", "calculations-spend"])
def test_day_tab_tables_head_their_months_with_the_quarter_band(client_logged, panel):
    content = client_logged.get(reverse("plans:tab_day")).content.decode()

    head = _panel(content, panel).split("<thead>")[1].split("</thead>")[0]
    band = re.search(r"<tr[^>]*>(.*?)</tr>", head, re.S).group(1)
    actual = [_band_cell(*cell) for cell in re.findall(r"<th([^>]*)>(.*?)</th>", band)]

    assert actual == [((), "", ""), *QUARTERS]


@pytest.mark.parametrize(
    "panel", ["day-plans", "calculations-spend", "calculations-check"]
)
def test_day_tab_tables_each_draw_a_title_and_twelve_months(client_logged, panel):
    DayPlanFactory(month=1, price=5_000)

    content = client_logged.get(reverse("plans:tab_day")).content.decode()

    table = _panel(content, panel)
    head = table.split("<thead>")[1].split("</thead>")[0]
    body = table.split("<tbody>")[1].split("</tbody>")[0]
    rows = [head.split("<tr")[-1], *body.split("<tr")[1:]]
    assert {len(re.findall(r"<t[hd]\b", row)) for row in rows} == {13}


# the marked row's place in its table: the spend table's eighth is the day plan's
@pytest.mark.parametrize("panel, row", [("day-plans", 0), ("calculations-spend", 7)])
def test_day_tab_marks_the_day_plan_cell_above_the_sum_per_day(
    client_logged, panel, row
):
    DayPlanFactory(month=1, price=5_000)

    content = client_logged.get(reverse("plans:tab_day")).content.decode()

    body = _panel(content, panel).split("<tbody>")[1]
    figures = re.findall(element("td", "main__figure") + "[^>]*>", body)
    over = element("td", "plans-table__over")
    marked = [divmod(i, 12) for i, cell in enumerate(figures) if re.match(over, cell)]
    january = (row, 0)
    assert marked == [january]


@pytest.mark.parametrize(
    "kind, panel",
    [
        pytest.param(INCOME, "income-plans", id="incomes"),
        pytest.param(EXPENSE, "everyday-expense-plans", id="expenses"),
        pytest.param(SAVING, "saving-plans", id="savings"),
        pytest.param(NECESSARY, "necessary-plans", id="necessary"),
    ],
)
def test_a_plans_table_beside_the_day_plans_marks_no_cell_over(
    client_logged, kind, panel
):
    # a day plan over its sum per day: the day tab marks it, this tab draws its own
    # plan's figure unmarked
    DayPlanFactory(month=1, price=5_000)
    kind.factory(month=1, price=2, **kind.owner())

    day = _panel(
        client_logged.get(reverse("plans:tab_day")).content.decode(), "day-plans"
    )
    table = _panel(client_logged.get(reverse(kind.tab)).content.decode(), panel)

    over = element("td", "plans-table__over")
    assert {
        "day plans over": len(re.findall(over, day)),
        "figure drawn": len(_month_cells(table, "0,02")),
        "figures over": len(re.findall(over, table)),
    } == {"day plans over": 1, "figure drawn": 1, "figures over": 0}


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

    assert form_posts_to(content, "generic-form") == url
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
    IncomePlanFactory(year=1999, month=4, price=123)
    data = {"year_from": "1999", "year_to": "2000", "income": True}

    response = client_logged.post(reverse("plans:copy"), data)

    stored = IncomePlan.objects.order_by("year").values_list(
        "year", "month", "price", "journal"
    )
    journal = main_user.journal.pk
    copied = [(1999, 4, 123, journal), (2000, 4, 123, journal)]
    assert (response.status_code, _trigger(response), list(stored)) == (
        204,
        {"reload": {}},
        copied,
    )


def test_copy_fails(client_logged):
    # one kind has nothing to copy, so the kind that has a plan stays uncopied too
    ExpensePlanFactory(year=1999)
    data = {"year_from": "1999", "year_to": "2000", "income": True, "expense": True}

    content = client_logged.post(reverse("plans:copy"), data).content.decode()

    stored = [
        list(model.objects.values_list("year", flat=True))
        for model in (IncomePlan, ExpensePlan)
    ]
    assert (field_errors(content), stored) == (
        [("income", "Nėra ką kopijuoti.")],
        [[], [1999]],
    )


def test_copy_year_to_same_as_user_year(main_user, client_logged):
    IncomePlanFactory(year=1999)

    select_year(main_user, 2000)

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
