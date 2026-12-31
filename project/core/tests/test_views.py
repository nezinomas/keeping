import re
from datetime import date

import pytest
import time_machine
from django.template.loader import render_to_string
from django.urls import reverse

from project.counts.models import Count, CountType
from project.counts.tests.factories import CountTypeFactory
from project.drinks.models import Drink, DrinkTarget
from project.expenses.models import Expense, ExpenseName
from project.incomes.models import Income, IncomeType

from .utils import (
    ATTRIBUTE,
    CSRF,
    IMAGE_MODAL,
    INVALID_CHOICE,
    LOG_OUT,
    ONE_BUNDLE,
    REQUIRED,
    SORT_PICK,
    SORT_TH_BUTTON,
    STALE,
    TAB_CONTENT_SYNC,
    TOO_SHORT_OF_3,
    at_least,
    element,
    field_errors,
    form_posts_to,
    hook,
    hooks_of,
    refused_form,
    render_cotton,
    switches,
)

pytestmark = pytest.mark.django_db

HTMX_CONFIG = "<meta name=\"htmx-config\" content='[^']*"


@pytest.mark.parametrize(
    "year, expect",
    [
        pytest.param(2010, 2010, id="in_range"),
        pytest.param(1000, 2005, id="far_before_first_record"),
        pytest.param(2002, 2005, id="before_first_record"),
        pytest.param(2003, 2003, id="first_record"),
        pytest.param(2021, 2021, id="coming_year"),
        pytest.param(2022, 2005, id="after_the_coming_year"),
        pytest.param(3000, 2005, id="far_ahead"),
    ],
)
@time_machine.travel("2020-01-01")
def test_set_year_saves_only_a_year_the_year_menu_offers(
    year, expect, main_user, client_logged
):
    main_user.year = 2005
    main_user.save()
    main_user.journal.first_record = date(2003, 5, 6)
    main_user.journal.save()
    client_logged.get(reverse("core:set_year", kwargs={"year": year}))
    main_user.refresh_from_db()

    assert main_user.year == expect


def test_set_year_returns_to_the_page_it_was_picked_on(client_logged):
    page = reverse("core:modal_image")

    response = client_logged.get(
        reverse("core:set_year", kwargs={"year": 2010}),
        HTTP_REFERER=f"http://testserver{page}",
    )

    assert (response.status_code, response.headers.get("Location")) == (302, page)


@pytest.mark.parametrize(
    "url, times",
    [
        pytest.param("bookkeeping:tab_overview", 1, id="base"),
        pytest.param("expenses:import", 1, id="import_page"),
        pytest.param("expenses:new", 0, id="form"),
    ],
)
def test_the_date_picker_translation_loads_once_on_a_page_none_on_a_form(
    client_logged, url, times
):
    response = client_logged.get(reverse(url))
    page = response.content.decode()

    script = r"<script[^>]*src=\"[^\"]*litepicker/translations/"
    head = page.split("</head>")[0]
    assert response.status_code == 200
    assert (
        len(re.findall(script + r"lt\.js\"", head)),
        len(re.findall(script, page)),
    ) == (times, times)


@pytest.fixture(name="base_page", scope="module")
def fixture_base_page(django_db_setup, draw_once):
    with draw_once(date(1999, 1, 1), year=1999) as (_, client):
        return client.get(reverse("bookkeeping:tab_overview")).content.decode()


@pytest.mark.parametrize(
    "pattern, times",
    [
        pytest.param(
            HTMX_CONFIG + re.escape('"includeIndicatorCSS": false'),
            1,
            id="no_indicator_css",
        ),
        pytest.param(
            HTMX_CONFIG + re.escape('"noSwap": [204, 304, "4xx", "5xx"]'),
            1,
            id="no_swap",
        ),
        pytest.param(
            HTMX_CONFIG + re.escape('"morphIgnore": ["data-htmx-powered", "value"]'),
            1,
            id="morph_ignore",
        ),
        pytest.param(
            HTMX_CONFIG + re.escape('"history": "reload"'),
            1,
            id="history_reload",
        ),
        pytest.param(
            rf"<div {hook('dropdown__menu')}[^>]*>\s*"
            rf'<button type="submit" form="logout">{LOG_OUT}</button>',
            1,
            id="log_out_button",
        ),
        pytest.param(
            r'</nav>\s*<script nonce="[^"]+">startMainMenu\(\);</script>\s*'
            r'<form id="logout" method="post" '
            rf'action="{reverse("users:logout")}">\s*'
            rf'<input {re.escape(CSRF)} value="\w+">\s*</form>',
            1,
            id="log_out_form",
        ),
        pytest.param(
            rf"(?s)<div {hook('phone-menu__foot')}>(?:(?!</div>).)*"
            rf'<button {hook("phone-menu__row")} type="submit" form="logout">{LOG_OUT}</button>',
            1,
            id="log_out_in_the_sheet",
        ),
        pytest.param(
            rf'<button type="button" {hook("phone-menu-open")}'
            r' popovertarget="phone-menu" aria-label="Meniu"></button>\s*</nav>',
            1,
            id="phone_menu_button",
        ),
        pytest.param(
            # shut as the page is left, as Tab leaves it and on a turn
            rf'<div id="phone-menu" {hook("phone-menu")} tabindex="-1" x-data'
            r' @pagehide\.window="[^"]+" @focusout="[^"]+"\s+x-init="[^"]+" popover>',
            1,
            id="phone_menu_popover",
        ),
        pytest.param('id="logout"', 1, id="one_log_out_form"),
        pytest.param(f'href="{reverse("users:logout")}"', 0, id="no_log_out_link"),
        pytest.param(
            r'(?s)\A(?:(?!htmx\.min\.js).)*<meta name="htmx-config".*?htmx\.min\.js',
            1,
            id="htmx_config_before_htmx",
        ),
        # closed until modal.js opens it
        pytest.param(
            r'<dialog\b(?=[^>]*\sid="mainModalContainer")'
            rf"(?=[^>]*\s{hook('modal')})(?![^>]*\sopen\b)[^>]*>\s*"
            r'<div\b(?=[^>]*\sid="mainModal")'
            rf"(?=[^>]*\s{hook('modal-dialog')})"
            r'(?=[^>]*\shx-target:inherited="#mainModal")'
            r'(?=[^>]*\sx-data="[^"]*\binserted: false\b)[^>]*></div>\s*</dialog>',
            1,
            id="main_modal",
        ),
        # beside it, not in a Tab: a Tab drawn anew leaves an open image
        pytest.param(IMAGE_MODAL, 1, id="image_modal"),
        # hidden until modal.js shows it; above the menu, which it pushes down
        pytest.param(
            rf'<body[^>]*>\s*{element("div", "page-stale")}(?=[^>]*\srole="alert")'
            rf"(?=[^>]*\shidden\b)[^>]*>{STALE}</div>",
            1,
            id="stale_strip",
        ),
    ],
)
@pytest.mark.no_main_user
def test_base_draws_each_shared_part_on_a_page(base_page, pattern, times):
    assert len(re.findall(pattern, base_page)) == times


@pytest.mark.parametrize(
    "url, grid",
    [
        pytest.param("expenses:index", True, id="grid"),
        pytest.param("drinks:index", False, id="no_grid"),
    ],
)
def test_a_paper_page_draws_its_tab_panel(client_logged, url, grid):
    content = client_logged.get(reverse(url)).content.decode()
    panels = re.findall(
        r'<main id="tab_content" class="([^"]*)" role="tabpanel"'
        r" :aria-labelledby=\"'tab-' \+ tab\">",
        content,
    )

    assert (content.count("<main"), ["grid-one-col" in c.split() for c in panels]) == (
        1,
        [grid],
    )


@pytest.mark.parametrize(
    "source, expected",
    [
        pytest.param(
            "{% extends 'core/paper_page.html' %}"
            '{% block subnav %}<nav id="own-subnav"></nav>{% endblock subnav %}',
            (["own-subnav"], 0),
            id="own",
        ),
        pytest.param("{% extends 'core/paper_page.html' %}", ([], 1), id="shared"),
    ],
)
def test_a_paper_page_draws_its_own_subnav_in_place_of_the_shared_one(source, expected):
    content = render_cotton(source, tabs=[], tab="data")

    # each subnav drawn above the tab panel, outside what a tab swaps
    above_panel = r'>(?=.*<main id="tab_content")'
    assert (
        re.findall(rf'<nav id="(own-subnav)"{above_panel}', content, re.S),
        len(
            re.findall(
                rf"<nav {hook('subnav')} {TAB_CONTENT_SYNC}{above_panel}", content, re.S
            )
        ),
    ) == expected


@pytest.mark.parametrize(
    "url, make_args",
    [
        pytest.param("expenses:index", lambda: [], id="expenses"),
        pytest.param("incomes:index", lambda: [], id="incomes"),
        pytest.param("books:index", lambda: [], id="books"),
        pytest.param("plans:index", lambda: [], id="plans"),
        pytest.param("counts:index", lambda: [CountTypeFactory().pk], id="counts"),
        pytest.param("drinks:index", lambda: [], id="drinks"),
        pytest.param("bookkeeping:tab_overview", lambda: [], id="bookkeeping"),
        pytest.param("bookkeeping:tab_days", lambda: [], id="month"),
    ],
)
def test_every_script_a_paper_page_runs_carries_the_csp_nonce(
    client_logged, url, make_args
):
    response = client_logged.get(reverse(url, args=make_args()))
    content = response.content.decode()

    # a chart's json_script is data, which CSP never runs
    scripts = [
        tag
        for tag in re.findall(r"<script\b[^>]*>", content)
        if 'type="application/json"' not in tag
    ]
    nonces = [re.findall(r'nonce="([^"]*)"', tag) for tag in scripts]
    request_nonce = str(response.context["csp_nonce"])
    assert (scripts != [], request_nonce not in {"", "None"}, nonces) == (
        True,
        True,
        [[request_nonce]] * len(scripts),
    )


TYPES_TABS = {
    ("expenses:tab_types", "/expenses/types/"): [
        ("title", "Rūšis / pavadinimas", "ascending"),
        ("this_year", "Šiemet", "descending"),
        ("last_year", "Pernai", "descending"),
        ("share", "Dalis", "descending"),
        ("last_expense", "Paskutinį kartą", "descending"),
    ],
    ("incomes:tab_types", "/incomes/types/"): [
        ("title", "Pajamų rūšis", "ascending"),
        ("this_year", "Šiemet", "descending"),
        ("last_year", "Pernai", "descending"),
        ("share", "Dalis", "descending"),
        ("last_income", "Paskutinį kartą", "descending"),
    ],
}


@pytest.mark.parametrize(
    "tab, order, sorted_as",
    [
        pytest.param(tab, key, direction, id=f"{tab[0]}-{key}")
        for tab, columns in TYPES_TABS.items()
        for key, _, direction in columns
    ],
)
def test_a_types_tab_keeps_only_its_order_wherever_it_points(
    client_logged, tab, order, sorted_as
):
    url_name, path = tab
    content = client_logged.get(reverse(url_name), {"order": order}).content.decode()

    assert {
        # pushed from the head and the control, so a reload keeps the sort
        "pushed": [
            bool(re.search(rf"<{start} hx-push-url:inherited=\"true\"[ >]", content))
            for start in ("thead", f"div {hook('sort-control')}")
        ],
        # the control's last pick is the one drawn
        "synced": bool(
            re.search(
                rf"<div {hook('sort-control')} [^>]*?{TAB_CONTENT_SYNC}>", content
            )
        ),
        # every header a button; the sorted one states its order
        "columns": [
            header
            for _, *header in re.findall(
                r'<th( aria-sort="[^"]*")?>\s*' + SORT_TH_BUTTON, content
            )
        ],
        "sorted": [
            (header_id, sort)
            for sort, header_id, *_ in re.findall(
                r'<th( aria-sort="[^"]*")?>\s*' + SORT_TH_BUTTON, content
            )
            if sort
        ],
        # the control picks every column, in the headers' order and words
        "picks": [
            (pick_id, url, target, label)
            for pick_id, _, url, target, label in SORT_PICK.findall(content)
        ],
        "pressed": [
            pick_id
            for pick_id, pressed, *_ in SORT_PICK.findall(content)
            if pressed == "true"
        ],
        # a save reloads the sort shown
        "reload": f'<div hx-get="{path}?order={order}" hx-target="#tab_content"'
        in content,
    } == {
        "pushed": [True, True],
        "synced": True,
        "columns": [
            [
                f"types-sort-{key}",
                direction,
                f"{path}?order={key}",
                "#tab_content",
                label,
            ]
            for key, label, direction in TYPES_TABS[tab]
        ],
        "sorted": [(f"types-sort-{order}", f' aria-sort="{sorted_as}"')],
        "picks": [
            (f"types-pick-{key}", f"{path}?order={key}", "#tab_content", label)
            for key, label, _ in TYPES_TABS[tab]
        ],
        "pressed": [f"types-pick-{order}"],
        "reload": True,
    }


@pytest.mark.parametrize("tab", [pytest.param(tab, id=tab[0]) for tab in TYPES_TABS])
def test_a_types_tab_head_and_viso_draw_only_its_columns(client_logged, tab):
    content = client_logged.get(reverse(tab[0])).content.decode()

    # the rows open by their Lead cell: no edit column in the head or the shared foot
    assert {
        part: len(re.findall(rf"<{cell}\b", re.search(part_of, content, re.S)[0]))
        for part, cell, part_of in (
            ("head", "th", r"<thead\b.*?</thead>"),
            ("foot", "td", r"<tfoot\b.*?</tfoot>"),
        )
    } == {"head": len(TYPES_TABS[tab]), "foot": len(TYPES_TABS[tab])}


# the three pages that draw core's Search form, each with its own words; the help is
# core's, so one test reads it on all three
EXPENSES_DATA = ("expenses:tab_data", {"month": "1"})
INCOMES_DATA = ("incomes:tab_data", {})
BOOKS_DATA = ("books:tab_data", {"scope": "year"})
SEARCH_PAGES = [
    pytest.param(EXPENSES_DATA, id="expenses"),
    pytest.param(INCOMES_DATA, id="incomes"),
    pytest.param(BOOKS_DATA, id="books"),
]
SEARCH_FORM_BLOCK = re.compile(r'<form\b[^>]*\bid="search-form".*?</form>', re.S)
SEARCH_HELP_BUTTON = re.compile(rf"<button\b([^>]*\s{hook('search-form__help')}[^>]*)>")
SEARCH_HELP_ROW = re.compile(
    rf'<dt><button type="button" {hook("search-help__example")}>([^<]*)</button></dt>'
    r"\s*<dd>([^<]*)</dd>"
)
# the card's two heads and its foot, the same words on every page
SEARCH_HELP_HEADS = ["Žodžiai", "Raktai – kai jų keli, įrašas turi tikti visiems"]
SEARCH_HELP_FOOT = ["Žodžiai, trumpesni nei 3 raidės, neieškomi."]


def _search_form(client, page):
    name, kwargs = page
    content = client.get(reverse(name, kwargs=kwargs)).content.decode("utf-8")
    return SEARCH_FORM_BLOCK.search(content)[0]


def _search_help_buttons(form):
    """The attributes a test reads of each Search help's **?** in `form`."""
    meant = ("type", "aria-label", "aria-controls", "aria-expanded", ":aria-expanded")
    return [
        {key: value for key, value in ATTRIBUTE.findall(attrs) if key in meant}
        for attrs in SEARCH_HELP_BUTTON.findall(form)
    ]


@pytest.mark.parametrize("page", SEARCH_PAGES)
def test_the_search_help_is_a_closed_question_mark_on_load(client_logged, page):
    form = _search_form(client_logged, page)

    assert (
        switches(form),
        re.search(r'<form\b[^>]*\sx-data="([^"]*)"', form)[1],
        _search_help_buttons(form),
        re.findall(r'<div id="search-help"[^>]*\sx-show="([^"]*)"', form),
    ) == (
        [],
        "{ search_str: '', help: false }",
        [
            {
                "type": "button",
                "aria-label": "Kaip ieškoti?",
                "aria-controls": "search-help",
                "aria-expanded": "false",
                ":aria-expanded": "help ? 'true' : 'false'",
            }
        ],
        ["help"],
    )


@time_machine.travel("1999-06-01")
@pytest.mark.parametrize(
    "page, rows",
    [
        pytest.param(
            EXPENSES_DATA,
            [
                (
                    "kuras",
                    "įrašai, kurių rūšyje, pavadinime ar pastaboje yra šis žodis",
                ),
                ("kuras dovana", "įrašai, kuriuose yra bent vienas iš žodžių"),
                ("kuras 1999", "tie patys, tik 1999 m."),
                ("kuras 1999-03", "tie patys, tik 1999 m. kovą"),
                ("-c kuras", "žodis tik rūšyje ar pavadinime"),
                ("-r dovana", "žodis tik pastaboje"),
                ("-y 1999", "viskas, kas 1999 m."),
                ("-m 3", "viskas, kas kovą, bet kurių metų"),
                (
                    "-c kuras -y 1999 -m 3",
                    "žodis tik rūšyje ar pavadinime, tik 1999 m. kovą",
                ),
            ],
            id="expenses",
        ),
        pytest.param(
            INCOMES_DATA,
            [
                ("atlyginimas", "įrašai, kurių rūšyje ar pastaboje yra šis žodis"),
                ("atlyginimas dovana", "įrašai, kuriuose yra bent vienas iš žodžių"),
                ("atlyginimas 1999", "tie patys, tik 1999 m."),
                ("atlyginimas 1999-03", "tie patys, tik 1999 m. kovą"),
                ("-c atlyginimas", "žodis tik rūšyje"),
                ("-r dovana", "žodis tik pastaboje"),
                ("-y 1999", "viskas, kas 1999 m."),
                ("-m 3", "viskas, kas kovą, bet kurių metų"),
                ("-c atlyginimas -y 1999 -m 3", "žodis tik rūšyje, tik 1999 m. kovą"),
            ],
            id="incomes",
        ),
        pytest.param(
            BOOKS_DATA,
            [
                (
                    "Tolkien",
                    "įrašai, kurių autoriaus varde, pavadinime ar pastaboje yra šis "
                    "žodis",
                ),
                ("Tolkien dovana", "įrašai, kuriuose yra bent vienas iš žodžių"),
                ("Tolkien 1999", "tie patys, tik pradėta skaityti 1999 m."),
                ("Tolkien 1999-03", "tie patys, tik pradėta skaityti 1999 m. kovą"),
                ("-c Tolkien", "žodis tik autoriaus varde ar pavadinime"),
                ("-r dovana", "žodis tik pastaboje"),
                ("-y 1999", "viskas, kas pradėta skaityti 1999 m."),
                ("-m 3", "viskas, kas pradėta skaityti kovą, bet kurių metų"),
                (
                    "-c Tolkien -y 1999 -m 3",
                    "žodis tik autoriaus varde ar pavadinime, tik pradėta skaityti "
                    "1999 m. kovą",
                ),
            ],
            id="books",
        ),
    ],
)
def test_the_search_help_pairs_each_example_with_what_it_finds_there(
    client_logged, page, rows
):
    form = _search_form(client_logged, page)

    assert (
        re.findall(rf"<h3 {hook('search-help__head')}>([^<]*)</h3>", form),
        SEARCH_HELP_ROW.findall(form),
        re.findall(rf"<p {hook('search-help__foot')}>([^<]*)</p>", form),
    ) == (SEARCH_HELP_HEADS, rows, SEARCH_HELP_FOOT)


SEARCH_EXAMPLE = r'<input type="search"[^>]*\splaceholder="([^"]*)"'


# its loader and its example too: each is one attribute or text of the form
@time_machine.travel("1999-06-01")
@pytest.mark.parametrize(
    "page, control, name",
    [
        pytest.param(
            EXPENSES_DATA,
            r'<input type="search"[^>]*\saria-label="([^"]*)"',
            "Ieškoti",
            id="box",
        ),
        pytest.param(
            EXPENSES_DATA,
            r'<button type="submit"[^>]*>\s*([^<]*?)\s*</button>',
            "Ieškoti",
            id="submit",
        ),
        pytest.param(
            EXPENSES_DATA,
            r'<button type="button"[^>]*\shx-get="[^"]*"[^>]*>\s*([^<]*?)\s*</button>',
            "Išvalyti",
            id="reset",
        ),
        pytest.param(
            EXPENSES_DATA,
            r'<form\b[^>]*\shx-indicator:inherited="([^"]*)"',
            "#indicator",
            id="loader",
        ),
        pytest.param(
            EXPENSES_DATA, SEARCH_EXAMPLE, "pvz. kuras 1999-03", id="expenses_example"
        ),
        pytest.param(
            INCOMES_DATA,
            SEARCH_EXAMPLE,
            "pvz. atlyginimas 1999-03",
            id="incomes_example",
        ),
        pytest.param(
            BOOKS_DATA, SEARCH_EXAMPLE, "pvz. Tolkien 1999-03", id="books_example"
        ),
    ],
)
def test_each_search_control_is_named(client_logged, page, control, name):
    form = _search_form(client_logged, page)

    assert re.findall(control, form) == [name]


# each app's new form, one row each: an invalid post saves nothing and draws the form
# to send again (Core knows no app, permitted-deviations.md, core-live-fixes 25)
@pytest.mark.parametrize(
    "url_of, data, errors, model",
    [
        pytest.param(
            lambda: reverse("drinks:new"),
            {"date": -2, "stdav": "x"},
            [
                ("date", "Įveskite tinkamą datą."),
                ("option", REQUIRED),
                ("stdav", "Įveskite skaičių."),
            ],
            Drink,
            id="drinks_new",
        ),
        pytest.param(
            lambda: reverse("drinks:target_new"),
            {"year": -2, "quantity": "x"},
            [
                ("year", at_least(0)),
                ("drink_type", REQUIRED),
                ("quantity", "Įveskite skaičių."),
            ],
            DrinkTarget,
            id="drinks_target_new",
        ),
        pytest.param(
            lambda: reverse("counts:new", kwargs={"pk": CountTypeFactory().pk}),
            {"date": -2, "quantity": "x"},
            [
                ("date", "Įveskite tinkamą datą."),
                ("count_type", REQUIRED),
                ("quantity", "Įveskite skaičių."),
            ],
            Count,
            id="counts_new",
        ),
        pytest.param(
            lambda: reverse("counts:type_new"),
            {"title": "X"},
            [("title", TOO_SHORT_OF_3.format(1))],
            CountType,
            id="counts_type_new",
        ),
        pytest.param(
            lambda: reverse("expenses:new"),
            {
                "date": "x",
                "price": "x",
                "quantity": 0,
                "account": "x",
                "expense_type": "x",
            },
            [
                ("date", "Įveskite tinkamą datą."),
                ("account", INVALID_CHOICE),
                ("expense_type", INVALID_CHOICE),
                ("expense_name", REQUIRED),
                ("price", "Įveskite skaičių."),
                ("quantity", at_least(1)),
            ],
            Expense,
            id="expenses_new",
        ),
        pytest.param(
            lambda: reverse("expenses:name_new"),
            {"title": "x", "parent": 0},
            [
                ("parent", INVALID_CHOICE),
                ("title", TOO_SHORT_OF_3.format(1)),
            ],
            ExpenseName,
            id="expenses_name_new",
        ),
        pytest.param(
            lambda: reverse("incomes:new"),
            {"date": "x", "price": "x", "account": "x", "income_type": "x"},
            [
                ("date", "Įveskite tinkamą datą."),
                ("account", INVALID_CHOICE),
                ("income_type", INVALID_CHOICE),
                ("price", "Įveskite skaičių."),
            ],
            Income,
            id="incomes_new",
        ),
        pytest.param(
            lambda: reverse("incomes:type_new"),
            {"title": ""},
            [
                ("title", REQUIRED),
                ("type", REQUIRED),
            ],
            IncomeType,
            id="incomes_type_new",
        ),
    ],
)
def test_an_invalid_new_post_saves_nothing_naming_each_error(
    client_logged, url_of, data, errors, model
):
    url = url_of()
    actual = client_logged.post(url, data).content.decode("utf-8")

    assert (
        field_errors(actual),
        form_posts_to(actual, "generic-form"),
        model.objects.exists(),
    ) == (errors, url, False)


def test_the_image_modal_draws_its_lines_its_image_and_a_close_button(client_logged):
    content = client_logged.get(reverse("core:modal_image")).content.decode()

    modal = (
        rf"<div {hook('modal-content')}[^>]*>\s*"
        rf"<div {hook('modal-body')}>\s*"
        r'<p role="status"[^>]*>Paveikslėlis įkeliamas…</p>\s*'
        r'<p role="alert"[^>]*>Paveikslėlio atidaryti nepavyko\.</p>\s*'
        r'<img alt="Čekio paveikslėlis"[^>]*>\s*</div>\s*'
        rf"<div {hook('modal-footer')}>\s*"
        rf'<button\b(?=[^>]*\stype="button")(?=[^>]*\s{hook("modal-close")})'
        r'(?=[^>]*\saria-label="Uždaryti")'
    )
    assert len(re.findall(modal, content)) == 1


@pytest.mark.parametrize(
    "template, title, code, line, hint",
    [
        pytest.param(
            "403.html",
            "Priėjimas negalimas",
            "403",
            "Tavo jėgos dar per silpnos",
            [],
            id="403",
        ),
        pytest.param(
            "404.html",
            "Nerasta",
            "404",
            "Tai ne tie puslapiai, kurių ieškai",
            [],
            id="404",
        ),
        pytest.param(
            "500.html",
            "Serverio klaida",
            "500",
            "Serveris perėjo į tamsiąją pusę",
            [],
            id="500",
        ),
        pytest.param(
            "403_csrf.html",
            "Priėjimas negalimas",
            "403",
            "Jaučiu sutrikimą formoje",
            ["Grįžkite atgal, perkraukite puslapį ir bandykite dar kartą"],
            id="403_csrf",
        ),
    ],
)
def test_an_error_page_names_its_error_with_a_link_home(
    template, title, code, line, hint
):
    # a page reads no context: this hint is never its own
    content = render_to_string(template, {"hint": "Ne šio puslapio"})

    assert {
        "language": re.findall(r'<html lang="([^"]*)">', content),
        "title": re.findall(r"<title>([^<]*)</title>", content),
        "stylesheets": re.findall(r"<link\b[^>]*\bstylesheet\b[^>]*>", content),
        "pages": len(
            re.findall(rf'<main id="error-page" {hook(f"error-{code}")}>', content)
        ),
        "label": re.findall(rf"<h1 {hook('error-page__label')}>([^<]*)</h1>", content),
        "code": re.findall(rf"<p {hook('error-page__code')}>([^<]*)</p>", content),
        "line": re.findall(rf"<p {hook('error-page__line')}>([^<]*)</p>", content),
        "hint": re.findall(rf"<p {hook('error-page__hint')}>([^<]*)</p>", content),
        "home": re.findall(r'<a id="back_button" href="([^"]*)">([^<]*)</a>', content),
    } == {
        "language": ["lt"],
        "title": [title],
        "stylesheets": ONE_BUNDLE,
        "pages": 1,
        "label": [title],
        "code": [code],
        "line": [line],
        "hint": hint,
        "home": [("/", "Grįžti į šviesiąją pusę")],
    }


@pytest.mark.parametrize(
    "open_page",
    [
        pytest.param(
            lambda client: client.get(reverse("bookkeeping:tab_overview")), id="page"
        ),
        pytest.param(lambda client: client.get(reverse("users:login")), id="login"),
        pytest.param(lambda client: client.get(reverse("error403")), id="403"),
        pytest.param(lambda client: client.get(reverse("error404")), id="404"),
        pytest.param(lambda client: client.get(reverse("error500")), id="500"),
        pytest.param(lambda _: refused_form(), id="403_csrf"),
    ],
)
def test_a_page_is_laid_out_at_the_phones_own_width(client_logged, open_page):
    content = open_page(client_logged).content.decode()

    head = content.partition("</head>")[0]
    assert re.findall(r'<meta name="viewport" content="([^"]*)">', head) == [
        "width=device-width, initial-scale=1"
    ]


HIGHCHARTS = ["highcharts/highcharts.js", "highcharts/themes/theme.js"]


@pytest.mark.parametrize(
    "flag, modules",
    [
        pytest.param("none", [], id="none"),
        pytest.param("bullet", ["highcharts/modules/bullet.js"], id="bullet"),
        pytest.param("heatmap", ["highcharts/modules/heatmap.js"], id="heatmap"),
        pytest.param(
            "lollipop",
            [
                "highcharts/highcharts-more.js",
                "highcharts/modules/dumbbell.js",
                "highcharts/modules/lollipop.js",
            ],
            id="lollipop",
        ),
    ],
)
def test_highcharts_loads_the_modules_its_flag_asks_for(flag, modules):
    content = render_to_string("highcharts.html", {flag: True, "csp_nonce": "n0"})

    # every script's (nonce, src): one of another shape is still read
    actual = re.findall(
        r'<script\b(?=[^>]*\snonce="([^"]*)")?(?=[^>]*\ssrc="([^"]*)")?', content
    )
    assert actual == [("n0", f"/static/{path}") for path in HIGHCHARTS + modules]


# modal.js reloads the Tab behind a form that stored a new row by this mark
@pytest.mark.parametrize(
    "form_action, expect",
    [("insert", 1), ("insert_close", 1), ("update", 0), ("", 0)],
)
def test_a_form_says_whether_it_inserts(form_action, expect):
    actual = render_to_string("core/generic_form.html", {"form_action": form_action})

    assert len(re.findall(r"<form\b[^>]*\sdata-hx-inserts\b", actual)) == expect


ROLES = ("button-primary", "button-danger")
# a worded button: the header's ✕ and the Search help's buttons carry none of these
FOOTER_BUTTON = re.compile(
    r'<button\b(?=[^>]*\sclass="([^"]*\bbutton-(?:secondary|active|danger)\b[^"]*)")'
    r"[^>]*>\s*([^<]*?)\s*</button>"
)


@pytest.mark.parametrize(
    "source, context, expect",
    [
        pytest.param(
            "{% include 'core/generic_form.html' %}",
            {"form_action": "insert"},
            [
                ("Uždaryti", ("glyph-close",)),
                ("Įrašyti ir kitą", ("glyph-plus",)),
                ("Įrašyti ir uždaryti", ("button-primary", "glyph-check")),
            ],
            id="insert",
        ),
        pytest.param(
            "{% include 'core/generic_form.html' %}",
            {"form_action": "update"},
            [
                ("Uždaryti", ("glyph-close",)),
                ("Atnaujinti ir uždaryti", ("button-primary", "glyph-check")),
            ],
            id="update",
        ),
        pytest.param(
            "{% include 'core/generic_form.html' %}",
            {"form_action": "insert_close"},
            [
                ("Uždaryti", ("glyph-close",)),
                ("Įrašyti ir uždaryti", ("button-primary", "glyph-check")),
            ],
            id="insert_close",
        ),
        pytest.param(
            "{% include 'core/generic_delete_form.html' %}",
            {},
            [("Uždaryti", ("glyph-close",)), ("Trinti", ("button-danger",))],
            id="delete",
        ),
        pytest.param(
            '<c-search-form url="/search/" reset_url="/reset/" />',
            {},
            [("Ieškoti", ("button-primary",)), ("Išvalyti", ())],
            id="search",
        ),
    ],
)
def test_each_footer_button_wears_its_role(source, context, expect):
    content = render_cotton(source, **context)

    actual = [
        (label, hooks_of(classes, *ROLES, "glyph-check", "glyph-close", "glyph-plus"))
        for classes, label in FOOTER_BUTTON.findall(content)
    ]
    assert actual == expect
