import re

import pytest
import time_machine
from django.urls import reverse

from project.counts.tests.factories import CountTypeFactory

from .utils import hook

pytestmark = pytest.mark.django_db

HTMX_CONFIG = "<meta name=\"htmx-config\" content='[^']*"


@pytest.mark.parametrize(
    "year, expect",
    [
        pytest.param(2010, 2010, id="in_range"),
        pytest.param(1000, 2005, id="before_first_record"),
        pytest.param(3000, 2005, id="after_this_year"),
    ],
)
@time_machine.travel("2020-01-01")
def test_set_year(year, expect, main_user, client_logged):
    main_user.year = 2005
    main_user.save()
    url = reverse("core:set_year", kwargs={"year": year})
    response = client_logged.get(url, follow=True)

    assert response.wsgi_request.user.year == expect


def test_base_reads_the_htmx_config_before_htmx(client_logged):
    content = client_logged.get(reverse("bookkeeping:index")).content.decode()

    assert content.index('<meta name="htmx-config"') < content.index("htmx.min.js")


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("bookkeeping:index", id="base"),
        pytest.param("expenses:import", id="import_page"),
    ],
)
def test_the_date_picker_translation_loads_once_on_the_page(client_logged, url):
    page = client_logged.get(reverse(url)).content.decode()
    form = client_logged.get(reverse("expenses:new")).content.decode()

    script = r"<script[^>]*src=\"[^\"]*litepicker/translations/"
    head = page.split("</head>")[0]
    assert len(re.findall(script + r"lt\.js\"", head)) == 1
    assert len(re.findall(script, page)) == 1
    assert not re.search(script, form)


@pytest.mark.parametrize(
    "pattern",
    [
        pytest.param(
            HTMX_CONFIG + re.escape('"includeIndicatorCSS": false'),
            id="no_indicator_css",
        ),
        pytest.param(
            HTMX_CONFIG + re.escape('"noSwap": [204, 304, "4xx", "5xx"]'),
            id="no_swap",
        ),
        pytest.param(
            HTMX_CONFIG + re.escape('"history": "reload"'), id="history_reload"
        ),
        pytest.param(
            rf"<div {hook('day-of-year')}><span>34 / <b>365</b></span></div>",
            id="day_of_year",
        ),
    ],
)
@time_machine.travel("1999-02-03")
def test_base_draws_each_shared_part_on_a_page(client_logged, pattern):
    content = client_logged.get(reverse("bookkeeping:index")).content.decode()

    assert re.search(pattern, content)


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
    "url, args",
    [
        pytest.param("expenses:index", [], id="expenses"),
        pytest.param("incomes:index", [], id="incomes"),
        pytest.param("books:index", [], id="books"),
        pytest.param("plans:index", [], id="plans"),
        # {counter} is the test's Counter's pk
        pytest.param("counts:index", ["{counter}"], id="counts"),
        pytest.param("drinks:index", [], id="drinks"),
        pytest.param("bookkeeping:index", [], id="bookkeeping"),
        pytest.param("bookkeeping:month", [], id="month"),
    ],
)
def test_every_script_a_paper_page_runs_carries_the_csp_nonce(client_logged, url, args):
    counter = CountTypeFactory()
    args = [arg.format(counter=counter.pk) for arg in args]
    response = client_logged.get(reverse(url, args=args))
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
        ("title", "Rūšis / pavadinimas"),
        ("this_year", "Šiemet"),
        ("last_year", "Pernai"),
        ("share", "Dalis"),
        ("last_expense", "Paskutinį kartą"),
    ],
    ("incomes:tab_types", "/incomes/types/"): [
        ("title", "Pajamų rūšis"),
        ("this_year", "Šiemet"),
        ("last_year", "Pernai"),
        ("share", "Dalis"),
        ("last_income", "Paskutinį kartą"),
    ],
}


@pytest.mark.parametrize(
    "tab, order",
    [
        pytest.param(tab, key, id=f"{tab[0]}-{key}")
        for tab, columns in TYPES_TABS.items()
        for key, _ in columns
    ],
)
def test_a_types_tab_keeps_only_its_order_wherever_it_points(client_logged, tab, order):
    url_name, path = tab
    content = client_logged.get(reverse(url_name), {"order": order}).content.decode()

    assert {
        # pushed, so a reload keeps the sort
        "pushed": bool(
            re.search(
                rf'<thead {hook("sortable-header-row")} hx-push-url:inherited="true">',
                content,
            )
        ),
        # the active column is a span, every other one a link
        "columns": re.findall(
            r"<th([^>]*)>\s*(?:<span>|<a role=\"button\" hx-get=\"([^\"]*)\""
            r' hx-target="#tab_content">)([^<]*)</',
            content,
        ),
        # a save reloads the sort shown
        "reload": f'<div hx-get="{path}?order={order}" hx-target="#tab_content"'
        in content,
    } == {
        "pushed": True,
        "columns": [
            ("", "" if key == order else f"{path}?order={key}", label)
            for key, label in TYPES_TABS[tab]
        ],
        "reload": True,
    }
