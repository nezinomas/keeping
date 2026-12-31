import json
import re
from datetime import date
from types import SimpleNamespace

import pytest
import time_machine
from django.template.loader import render_to_string
from django.urls import reverse

from ...core.lib.money_cells import NOTHING
from ...core.mixins import kwargs as core_kwargs
from ...core.tests.utils import (
    BIN_HEAD,
    FIGURE_STATE,
    FILLED_FIGURE,
    NOT_FOUND,
    PAGE_TITLE,
    PAPER_PARTS,
    acts_both_ways,
    bar_controls,
    both_ways,
    chart_data,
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
    hooks_of,
    lead_cell_forms,
    lead_text,
    nav_tabs,
    page_headings,
    paper_page_parts,
    phone_pair,
    popover_menus,
    quantity_at_most,
    quick_add_bar,
    select_year,
    stat_card_edit_urls,
    stat_card_figures,
    stat_card_values,
    stat_cards,
    view_for,
)
from ...users.tests.factories import User
from .. import forms, models, views
from ..services.index_tab import ConversionRowViewModel, StdAvViewModel
from .factories import DrinkFactory, DrinkTargetFactory
from .services.card_notes import ARROW_NOTE

pytestmark = pytest.mark.django_db

TABS = {
    "index": "drinks:tab_index",
    "trends": "drinks:tab_trends",
    "habits": "drinks:tab_habits",
    "risk": "drinks:tab_risk",
    "history": "drinks:tab_history",
    "data": "drinks:tab_data",
}


# IndexView
@pytest.mark.no_main_user
def test_index_heads_the_page_where_only_a_reader_hears_it(index_page):
    assert page_headings(index_page) == [(("visually-hidden",), "Gėrimai")]


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="page"),
        # the fragment carries the title so htmx can swap it
        pytest.param({"HTTP_HX_REQUEST": "true"}, id="fragment"),
    ],
)
def test_tab_names_itself_in_the_browser_title(client_logged, headers):
    response = client_logged.get(reverse("drinks:tab_trends"), **headers)

    assert "<title>Gėrimai | Tendencijos</title>" in response.content.decode()


@pytest.mark.parametrize(
    "headers", [{"HX-Request": "true"}, {}], ids=["fragment", "page"]
)
def test_only_the_open_tab_reloads_on_its_trigger(client_logged, headers):
    content = client_logged.get("/drinks/data/", headers=headers).content.decode()

    listener = (
        '<div hx-get="/drinks/data/" hx-target="#tab_content" '
        'hx-trigger="reload from:body" hx-sync="#tab_content:replace" '
        'id="tab-reload" data-tab="data"></div>'
    )
    assert (
        content.count(listener),
        content.count(" from:body"),
        len(re.findall(r'hx-trigger="[^"]*\breload[^"]* from:', content)),
    ) == (1, 1, 1)


@pytest.mark.no_main_user
def test_index_takes_its_legend_position_from_the_paper_charts(index_page):
    # chart_paper.js places every paper legend, so Drinks keeps no file of its own
    assert (
        len(re.findall(r'<script[^>]* src="[^"]*js/chart_paper\.js"', index_page)),
        len(
            re.findall(
                r'<script[^>]* src="[^"]*js/chart_drinks_legend\.js"', index_page
            )
        ),
    ) == (1, 0)


@pytest.mark.parametrize(
    "pattern",
    [
        # a drink is added from the bottom-pill widget, not from the nav
        pytest.param(rf'<button type="button" {hook("quick-add__pill")}', id="pill"),
        pytest.param(
            r'<form hx-post="/drinks/quick_add/"[^>]*hx-on::after:request="'
            r"[^\"]*if \(response\.raw\.ok\) \{ sheet\.drinkSaved\(\);",
            id="posts_and_closes_on_success",
        ),
        pytest.param(
            r'<input type="text" name="quantity"[^>]*x-model="quantity"',
            id="quantity_field",
        ),
        pytest.param(
            rf"<div {hook('quick-add__type')}>\s*"
            r'<select name="option"[^>]*\sx-model="option"',
            id="drink_type_field",
        ),
        pytest.param(
            rf'<div {hook("quick-add__day")}>\s*<select name="date"', id="day_field"
        ),
        pytest.param(
            r'<form hx-post="/drinks/quick_add/".*?'
            rf'<button type="submit" {hook("button-secondary")}>.*?</form>',
            id="submit",
        ),
        pytest.param(
            rf'<button type="button" {hook("button-secondary")}\s*'
            r'hx-get="/drinks/new/" hx-target="#mainModal" hx-sync="this:drop"',
            id="more_opens_the_full_form",
        ),
        # the sheet's state lives on the bar, so the pill and the sheet share one scope
        pytest.param(
            rf'<div {hook("quick-add")} id="quick-add" x-data="\{{\s*open: false,',
            id="state_on_the_bar",
        ),
        pytest.param(
            r"x-data=\"\{[^\"]*defaults: "
            r"\{ beer: '1', wine: '150', vodka: '40', stdav: '1' \}",
            id="serving_defaults",
        ),
        pytest.param(
            rf'<div {hook("quick-add")} id="quick-add" x-data="[^"]*" '
            r'@keydown\.window\.escape="\$event\.repeat \|\| '
            r"document\.querySelector\(':modal'\) \|\| close\(\)\"",
            id="escape_closes",
        ),
    ],
)
@pytest.mark.no_main_user
def test_index_quick_add_carries(index_page, pattern):
    assert len(re.findall(pattern, index_page, re.S)) == 1


@pytest.mark.parametrize(
    "absent, present, times",
    [
        # the quantity field's separator is a widget attribute, not an inline script
        pytest.param(
            r"<script(?![^>]* src=)[^>]*>(?:(?!</script>).)*input\.value\.replace",
            r"<script(?![^>]* src=)[^>]*>",
            5,
            id="inline_separator_script",
        ),
        # the page's own control is not an out-of-band copy of itself
        pytest.param(
            r'<div id="drink-type-control"[^>]*hx-swap-oob',
            r'<div id="drink-type-control"[^>]*>',
            1,
            id="switcher_swapped_out_of_band",
        ),
    ],
)
@pytest.mark.no_main_user
def test_index_carries_no(index_page, absent, present, times):
    assert (
        len(re.findall(present, index_page, re.S)),
        len(re.findall(absent, index_page, re.S)),
    ) == (times, 0)


@pytest.mark.no_main_user
def test_the_nav_draws_every_tab_in_order(index_page):
    assert nav_tabs(index_page) == [
        ("index", "/drinks/index/", "Apžvalga"),
        ("trends", "/drinks/trends/", "Tendencijos"),
        ("habits", "/drinks/habits/", "Įpročiai"),
        ("risk", "/drinks/risk/", "Rizikos"),
        ("history", "/drinks/history/", "Istorija"),
        ("data", "/drinks/data/", "Duomenys"),
    ]


@pytest.mark.no_main_user
def test_index_nav_tracks_the_open_tab_in_alpine(index_page):
    # rendered once on Overview, so the mark moves client-side from there
    habits = tab_button(index_page, "habits")
    active = element("button", "tab", "active")
    assert (
        "@click=\"tab = 'habits'\"" in habits,
        "x-bind=\"marks('habits')\"" in habits,
        [tab for tab in TABS if re.match(active, tab_button(index_page, tab))],
    ) == (True, True, ["index"])


@pytest.mark.no_main_user
def test_index_drink_type_links_ask_without_leaving_the_page(index_page):
    links = re.findall(
        r'<a\b[^>]* href="(/drinks/drink_type/\w+/)" hx-get="([^"]*)"'
        r' hx-swap="none">([^<]*)</a>',
        index_page,
    )

    assert links == [
        (f"/drinks/drink_type/{unit}/", f"/drinks/drink_type/{unit}/", label)
        for unit, label in (
            ("beer", "Alus"),
            ("wine", "Vynas"),
            ("vodka", "Degtinė"),
            ("stdav", "Std Av"),
        )
    ]


@pytest.mark.no_main_user
def test_index_switcher_sits_in_the_quick_add_bar(index_page):
    # the nav lost it: the bar is the only place a drink type is chosen
    nav = re.search(rf"{element('nav', 'subnav')}.*?</nav>", index_page, re.S).group()
    assert (
        len(re.findall(rf"<div {hook('quick-add__bar')}>", index_page)),
        index_page.count('id="drink-type-control"'),
        re.findall(element("[a-z]+", "dropdown"), nav),
    ) == (1, 1, [])


@pytest.mark.no_main_user
def test_index_units_are_a_control_of_the_bar_drawn_once(index_page):
    assert bar_controls(index_page) == (
        [((), ' id="drink-type-control"')],
        1,
        [],
    )


@pytest.mark.no_main_user
def test_a_phone_keeps_the_pages_own_quick_pill_in_the_drinks_place(index_page):
    assert phone_pair(index_page) == [
        (False, "/expenses/new/", "Išlaidas"),
        (True, "", "Įrašyti gėrimą"),
    ]


def test_index_quick_add_preselects_the_users_drink_type(client_logged, main_user):
    main_user.drink_type = "wine"
    main_user.save()

    response = client_logged.get(reverse("drinks:index"))
    content = response.content.decode()

    assert re.search(
        rf'<div {hook("quick-add")} id="quick-add" x-data="\{{\s*open: false,'
        r"\s*option: 'wine',",
        content,
    )
    assert re.findall(r'<option value="(\w+)" selected>', content) == ["wine"]


def test_index_units_open_from_a_button_naming_the_unit(main_user, client_logged):
    main_user.drink_type = "wine"
    main_user.save()

    content = client_logged.get(reverse("drinks:index")).content.decode()

    assert popover_menus(quick_add_bar(content)) == {
        "buttons": [("drink-type-menu", "Vynas")],
        "menus": ["drink-type-menu"],
    }


@pytest.mark.parametrize(
    "url_name, control",
    [
        pytest.param(
            "drinks:tab_trends",
            rf"<div {hook('dropdown')}>\s*"
            + element("button", "dropdown__btn")
            + r'[^>]*\spopovertarget="drink-type-menu">Vynas</button>',
            id="choice",
        ),
        pytest.param(
            "drinks:tab_risk",
            rf"<span {hook('drink-type-fixed')}>",
            id="fixed",
        ),
    ],
)
def test_tab_reload_swaps_the_switcher_out_of_band(
    url_name, control, main_user, client_logged
):
    main_user.drink_type = "wine"
    main_user.save()

    response = client_logged.get(reverse(url_name), HTTP_HX_REQUEST="true")

    oob = r'<div id="drink-type-control" hx-swap-oob="outerMorph">'
    assert re.search(oob + control, response.content.decode())


@pytest.mark.parametrize("url_name", ["drinks:tab_habits", "drinks:tab_risk"])
def test_tab_reading_std_av_says_the_whole_tab_is_in_it(url_name, client_logged):
    response = client_logged.get(reverse(url_name), HTTP_HX_REQUEST="true")
    content = response.content.decode()

    assert re.search(
        rf"<span {hook('drink-type-fixed')}>"
        rf"<span {hook('drink-type-note')}>Duomenys rodomi</span>"
        rf"<span {hook('drink-type-unit')}>\[ Std Av \]</span>"
        "</span></div>",
        content,
    )


def test_tab_choosing_the_unit_carries_no_caption(client_logged):
    response = client_logged.get(reverse("drinks:tab_trends"), HTTP_HX_REQUEST="true")

    assert not re.search(element("span", "drink-type-note"), response.content.decode())


def test_tab_reading_no_amount_empties_the_control(client_logged):
    response = client_logged.get(reverse("drinks:tab_data"), HTTP_HX_REQUEST="true")
    content = response.content.decode()

    assert '<div id="drink-type-control" hx-swap-oob="outerMorph"></div>' in content


# Tab urls
def tab_button(content: str, name: str) -> str:
    match = re.search(rf'<button\s+id="tab-{name}".*?</button>', content, re.S)

    assert match, f"no button rendered for the {name} tab"
    return match.group()


@pytest.mark.parametrize(
    "headers, whole",
    [
        pytest.param({}, True, id="page"),
        # the page a fragment lands in owns the nav and the bar
        pytest.param({"HTTP_HX_REQUEST": "true"}, False, id="fragment"),
        pytest.param(
            {"HTTP_HX_REQUEST": "true", "HTTP_HX_HISTORY_RESTORE_REQUEST": "true"},
            True,
            id="history_restore",
        ),
    ],
)
def test_tab_url_serves_the_whole_page_unless_htmx_swaps_it(
    client_logged, headers, whole
):
    content = client_logged.get(reverse("drinks:tab_risk"), **headers).content.decode()

    assert paper_page_parts(content) == dict.fromkeys(PAPER_PARTS, whole)


@pytest.mark.parametrize("tab", ["index", "risk"])
def test_tab_url_opens_on_its_own_tab(client_logged, tab):
    content = client_logged.get(reverse(TABS[tab])).content.decode()

    assert (
        re.findall(
            rf"<div {hook('paper-skin')} x-data=\"{{ tab: '(\w+)' }}\">", content
        ),
        [name for name in TABS if 'aria-selected="true"' in tab_button(content, name)],
    ) == ([tab], [tab])


@pytest.mark.parametrize(
    "pattern",
    [
        pytest.param(r'\shx-push-url="true"', id="pushes_its_url"),
        pytest.param(r'\shx-indicator="#indicator"', id="shows_the_loader"),
        pytest.param(r'\srole="tab"', id="is_a_tab"),
        pytest.param(r'\saria-controls="tab_content"', id="controls_the_panel"),
    ],
)
@pytest.mark.no_main_user
def test_a_tab_button(index_page, pattern):
    assert len(re.findall(pattern, tab_button(index_page, "risk"))) == 1


@pytest.mark.parametrize(
    "open_attr, closed_attr",
    [
        pytest.param(
            'aria-selected="true"',
            'aria-selected="false"',
            id="only_the_open_tab_is_selected",
        ),
        # arrow keys move between tabs, so Tab enters the row once and leaves it
        pytest.param(
            'tabindex="0"',
            'tabindex="-1"',
            id="the_open_tab_is_the_only_one_in_the_focus_order",
        ),
    ],
)
@pytest.mark.no_main_user
def test_the_open_tab_alone_is_marked_open(index_page, open_attr, closed_attr):
    assert [
        (
            open_attr
            if open_attr in button
            else closed_attr
            if closed_attr in button
            else ""
        )
        for button in (tab_button(index_page, tab) for tab in TABS)
    ] == [open_attr] + [closed_attr] * (len(TABS) - 1)


PANEL_TITLE = re.compile(rf"<h2 {hook('panel__title')}>([^<]*)</h2>")


@pytest.fixture(name="seeded_tabs", scope="module")
def fixture_seeded_tabs(django_db_setup, draw_once):
    # the Converted table draws only over the year that holds the drink
    with draw_once(date(1999, 1, 1), year=1999) as (user, client):
        DrinkFactory(user=user, date=date(1999, 1, 1), stdav=1, option="beer")

        return {
            tab: client.get(reverse(TABS[tab])).content.decode()
            for tab in ("index", "habits", "history", "trends", "risk")
        }


@pytest.mark.parametrize(
    "tab, titles",
    [
        pytest.param(
            "index",
            ["Suvartota per mėnesį", "Kalendorius", "Perskaičiuota, vnt"],
            id="index",
        ),
        pytest.param(
            "habits", ["Savaitės dienų profilis", "Tipiniai metai"], id="habits"
        ),
        pytest.param("history", ["Gėrimai", "Metų palyginimas"], id="history"),
        pytest.param(
            "trends",
            ["Slenkantis vidurkis", "Kaupiamasis (metų palyginimas)"],
            id="trends",
        ),
        pytest.param(
            "risk",
            [
                "Savaitės vartojimas ir rizikos zonos",
                "Rizikingo vartojimo dienos per mėnesį",
            ],
            id="risk",
        ),
    ],
)
@pytest.mark.no_main_user
def test_tab_titles_its_panels(seeded_tabs, tab, titles):
    assert PANEL_TITLE.findall(seeded_tabs[tab]) == titles


@pytest.mark.parametrize(
    "tab, charts, markup",
    [
        # One Drink: 1999-01-01 (a Friday), 1 Std Av of beer. A beer is 2.5 Std Av
        # and 500 ml, so the Drink is 0.4 beer and 200 ml.
        pytest.param(
            "index",
            [
                # 0.4 beer in January
                ("quantity", lambda p: p["data"][:2], [0.4, 0.0]),
                # 200 ml over January's 31 days
                ("consumption", lambda p: p["data"][:2], [6.45161, 0.0]),
            ],
            # the Converted table's rows exist only while the breakdown has data
            (
                r"<tr>\s*<td\b[^>]*>Alus, 0,5L</td>\s*"
                rf"{FILLED_FIGURE}0,40</td>"
                rf"(?:\s*{FIGURE_STATE}){{3}}\s*</tr>",
                rf"<tr {hook('main__total')}>\s*<td\b[^>]*>Std Av</td>",
            ),
            id="index",
        ),
        pytest.param(
            "habits",
            [
                # Friday is the fifth weekday; 1999 has 53 of them, so 1 / 53 = 1.9 %
                (
                    "weekday",
                    lambda p: p["layers"][0]["drinking_day_share"][:6],
                    [0.0, 0.0, 0.0, 0.0, 1.9, 0.0],
                ),
                (
                    "weekday",
                    lambda p: p["layers"][0]["intensity"][:6],
                    [0.0, 0.0, 0.0, 0.0, 1.0, 0.0],
                ),
            ],
            (),
            id="habits",
        ),
        pytest.param(
            "trends",
            [
                ("trend", lambda p: p["daily"][:2], [200.0, 0.0]),
                # 200 ml over a full window: 200 / 7 and 200 / 30, rounded to whole ml
                ("trend", lambda p: p["rolling_7"][:1], [29.0]),
                ("trend", lambda p: p["rolling_30"][:1], [7.0]),
            ],
            (),
            id="trends",
        ),
        pytest.param(
            "risk",
            [
                # the Friday sits in the week that starts on Monday 1998-12-28
                ("weekly", lambda p: p["categories"][:2], ["1998-12-28", "1999-01-04"]),
                ("weekly", lambda p: p["data"][:2], [1.0, 0.0]),
                # 1 Std Av is no Heavy day
                ("heavy", lambda p: p["data"][:2], [0, 0]),
            ],
            (),
            id="risk",
        ),
    ],
)
@pytest.mark.no_main_user
def test_tab_renders_its_charts(seeded_tabs, tab, charts, markup):
    page = flat_figure_cells(seeded_tabs[tab])

    assert (
        [series(chart_data(page, chart)) for chart, series, _ in charts],
        [len(re.findall(row, page)) for row in markup],
    ) == (
        [pytest.approx(expect, abs=1e-5) for *_, expect in charts],
        [1] * len(markup),
    )


def test_std_av_table_marks_the_total_row_by_its_state_not_its_title():
    rows = [
        ConversionRowViewModel("x Av", 1.0, 1.0, 1.0, 1.0, is_total=False),
        ConversionRowViewModel("Std vnt", 2.0, 2.0, 2.0, 2.0, is_total=True),
    ]

    html = render_to_string(
        "drinks/includes/tbl_std_av.html", {"ctx": StdAvViewModel(items=rows)}
    )

    rows = re.findall(r'<tr(?: class="([^"]*)")?>\s*<td\b[^>]*>([^<]*)</td>', html)
    assert [(hooks_of(classes, "main__total"), title) for classes, title in rows] == [
        ((), "x Av"),
        (("main__total",), "Std vnt"),
    ]


# each period under its column, and a figure that reads 0 as the empty mark
@pytest.mark.parametrize(
    "figures, cells",
    [
        pytest.param(
            (1.0, 2.0, 3.0, 4.0),
            [("", "1,00"), ("", "2,00"), ("", "3,00"), ("", "4,00")],
            id="periods",
        ),
        pytest.param(
            (1.0, 0.0, 0.004, 0.5),
            [("", "1,00"), ("empty", NOTHING), ("empty", NOTHING), ("", "0,50")],
            id="zeros",
        ),
    ],
)
def test_std_av_table_draws_each_period_under_its_column(figures, cells):
    rows = [ConversionRowViewModel("x Av", *figures, is_total=False)]

    html = render_to_string(
        "drinks/includes/tbl_std_av.html", {"ctx": StdAvViewModel(items=rows)}
    )

    assert re.findall(FIGURE_STATE, flat_figure_cells(html)) == cells


# no rows when nothing was drunk or no day of the year has passed: "No data", true of
# both, not "no records", which a year still to come may hold
def test_std_av_table_with_no_rows_gives_way_to_a_notice():
    html = render_to_string(
        "drinks/includes/tbl_std_av.html", {"ctx": StdAvViewModel(items=[])}
    )

    assert (
        "<table" in html,
        re.findall(rf"<div {hook('alert')}>\s*([^<]*?)\s*</div>", html),
    ) == (False, ["Nėra duomenų"])


@pytest.mark.parametrize(
    "dates, classes",
    [
        pytest.param(
            [date(2000, 1, 5), date(1999, 1, 5)],
            ["", "table-group-divider"],
            id="two_januaries",
        ),
        pytest.param(
            [date(1999, 3, 5), date(1999, 1, 9), date(1999, 1, 5)],
            ["", "table-group-divider", ""],
            id="two_months",
        ),
    ],
)
def test_data_list_divides_each_month(dates, classes):
    # no Drinks page lists two years, so the list is rendered alone
    rows = [DrinkFactory(date=on) for on in dates]

    html = render_to_string("drinks/tab_data.html", {"object_list": rows})

    assert [
        divider(found)
        for found in re.findall(r'<tr hx-get="[^"]*"[^>]*class="([^"]*)"', html)
    ] == classes


@pytest.mark.parametrize(
    "tab, cards",
    [
        (
            "index",
            [
                "Blaivios dienos",
                "Vartojimo dienos",
                "Std vnt.",
                "Vidutiniškai per dieną",
                "Grynas alkoholis",
                "Dienos riba",
            ],
        ),
        ("habits", ["Vienai vartojimo dienai"]),
        (
            "trends",
            [
                "Tendencija (2 savaitės)",
                "Tendencija (mėnuo)",
                "Tendencija (90 dienų)",
                "Šiemet vs pernai",
                "Metų prognozė",
            ],
        ),
        (
            "risk",
            [
                "Ši savaitė",
                "Blogiausia savaitė",
                "Savaitės virš ribos",
                "Rizikingo vartojimo dienos",
            ],
        ),
    ],
)
@pytest.mark.no_main_user
def test_tab_renders_its_cards(seeded_tabs, tab, cards):
    assert [label for label, *_ in stat_cards(seeded_tabs[tab])] == cards


def test_tab_index_without_drinks_draws_each_card_empty(client_logged):
    page = client_logged.get(reverse(TABS["index"])).content.decode()

    assert [(figure, note) for _label, figure, note in stat_cards(page)] == [
        ("&mdash;", "Nėra duomenų"),
    ] * 5 + [("&mdash;", "Riba nenustatyta")]


@pytest.mark.no_main_user
def test_back_reloads_the_page_rather_than_restoring_a_snapshot(index_page):
    # htmx 4 has no ajax history restore, so Back is a plain page load
    assert (
        len(re.findall(rf"{element('div', 'paper-skin')}[^>]*x-data=", index_page)),
        len(
            re.findall(
                rf"{element('div', 'paper-skin')}[^>]*hx-history=\"false\"", index_page
            )
        ),
        len(
            re.findall(
                r"<script[^>]*>(?:(?!</script>).)*htmx\.config\.refreshOnHistoryMiss",
                index_page,
                re.S,
            )
        ),
    ) == (1, 0, 0)


# TabIndex View
def test_tab_index_titles_the_converted_panel(client_logged):
    content = client_logged.get(reverse("drinks:tab_index")).content.decode()

    assert re.findall(
        rf"<h2 {hook('panel__title')}>Perskaičiuota, vnt</h2>\s*"
        rf"<p {hook('panel__subtitle')}>([^<]*)</p>",
        content,
    ) == ["Tas pats alkoholio kiekis perskaičiuotas skirtingiems gėrimų tipams."]


@pytest.mark.parametrize(
    "markup",
    [
        pytest.param(
            element("section", "panel", "panel--table") + r'[^>]* id="breakdown">',
            id="breakdown_is_a_table_panel",
        ),
        # the Panel title carries the caption's text, so a sighted user reads it
        # once; the table still names itself for a screen reader
        pytest.param(
            rf"<caption {hook('visually-hidden')}>",
            id="breakdown_caption_is_visually_hidden",
        ),
        # the Converted table sits in its scroll wrapper
        pytest.param(
            r'id="breakdown">(?:(?!</section>)[\s\S])*?'
            + element("div", "table-responsive")
            + r"[^>]*>\s*<table",
            id="breakdown_table_scrolls_in_its_wrapper",
        ),
        pytest.param(
            element("section", "panel") + r'[^>]* id="panel-overview">',
            id="overview_keeps_its_frame",
        ),
        pytest.param(
            element("section", "panel") + r'[^>]* id="panel-calendar">',
            id="calendar_keeps_its_frame",
        ),
    ],
)
@pytest.mark.no_main_user
def test_tab_index_panels_carry_their_markup(seeded_tabs, markup):
    assert len(re.findall(markup, seeded_tabs["index"])) == 1


# each tab, and the history tab's comparison, which it loads on its own
@pytest.mark.parametrize(
    "url_name, kwargs",
    [*((name, {}) for name in TABS.values()), ("drinks:compare", {"qty": 2})],
)
def test_tab_query_count_does_not_grow_with_the_drinks(client_logged, url_name, kwargs):
    url = reverse(url_name, kwargs=kwargs)

    # the year read reaches back into last year, so both years grow
    for year in (1999, 1998):
        for i in range(2):
            DrinkFactory(date=date(year, 1, i + 1))
    two = count_queries(lambda: client_logged.get(url))

    for year in (1999, 1998):
        for i in range(2, 6):
            DrinkFactory(date=date(year, 1, i + 1))
    six = count_queries(lambda: client_logged.get(url))

    assert six == two


def _edit_of(factory, url_name):
    return lambda: reverse(url_name, kwargs={"pk": factory().pk})


@pytest.mark.parametrize(
    "url_of",
    [
        pytest.param(_edit_of(DrinkTargetFactory, "drinks:target_update"), id="stored"),
        pytest.param(lambda: "/drinks/target/new/", id="none"),
    ],
)
def test_tab_index_daily_limit_edit_link_opens_the_years_target(client_logged, url_of):
    edit_url = url_of()

    content = client_logged.get(reverse("drinks:tab_index")).content.decode()

    assert stat_card_edit_urls(content) == [edit_url]


@pytest.mark.parametrize(
    "factory, label, meta",
    [
        pytest.param(DrinkTargetFactory, "Dienos riba", "trend-card__edit", id="edit"),
        pytest.param(
            DrinkFactory, "Vidutiniškai per dieną", "trend-card__info", id="info"
        ),
    ],
)
def test_tab_index_meta_element_sits_above_the_unit(
    client_logged, factory, label, meta
):
    factory()

    content = client_logged.get(reverse("drinks:tab_index")).content.decode()

    value = stat_card_values(content)[label]
    parts = sorted(
        (found.start(), name)
        for name in (meta, "trend-card__unit")
        for found in re.finditer(rf"<\w+\b[^>]*?{hook(name)}", value)
    )
    assert [name for _, name in parts] == [meta, "trend-card__unit"]


def test_tab_index_renders_the_direction_arrow_in_its_own_element(client_logged):
    # the arrow is set below the figure's size, so it needs its own element;
    # Drinking days has a direction only with a year to compare against
    DrinkFactory(date=date(1999, 1, 10), stdav=7)
    DrinkFactory(date=date(1998, 1, 10), stdav=8)

    content = client_logged.get(reverse("drinks:tab_index")).content.decode()

    value = stat_card_values(content)["Vartojimo dienos"]
    arrow = rf"<span {hook('trend-card__arrow')}>([^<]*)</span>"
    assert re.findall(arrow, value) == ["&darr;"]


def test_tab_index_renders_the_state_modifier_for_a_compared_card(client_logged):
    DrinkFactory(date=date(1999, 1, 10), stdav=7)
    DrinkFactory(date=date(1998, 1, 10), stdav=8)

    content = client_logged.get(reverse("drinks:tab_index")).content.decode()

    values = stat_card_values(content)
    no_state = rf"<div {hook('trend-card__value--')}>"
    improving = rf"<div {hook('trend-card__value--improving')}>"
    assert re.match(improving, values["Vartojimo dienos"]) is not None
    assert [label for label, v in values.items() if re.findall(no_state, v)] == []


def test_tab_index_renders_the_unit_apart_from_the_figure(client_logged):
    # the skin sets a unit at a third of the figure's size, so it needs an element
    DrinkFactory()

    content = client_logged.get(reverse("drinks:tab_index")).content.decode()

    value = stat_card_values(content)["Grynas alkoholis"]
    assert re.findall(rf"<span {hook('trend-card__unit')}>([^<]*)</span>", value) == [
        "L"
    ]


def test_tab_index_omits_the_unit_element_when_there_is_no_unit(client_logged):
    DrinkFactory()

    content = client_logged.get(reverse("drinks:tab_index")).content.decode()

    values = stat_card_values(content)
    empty_unit = rf"<span {hook('trend-card__unit')}></span>"
    assert [label for label, v in values.items() if re.findall(empty_unit, v)] == []


def test_tab_index_calendar_days_are_reachable_by_keyboard(client_logged):
    DrinkFactory(date=date(1999, 1, 5), stdav=2.5, option="beer")

    content = client_logged.get(reverse("drinks:tab_index")).content.decode()

    assert re.search(
        rf'<i {hook(r"l\d")}[^>]* role="img" tabindex="-1" aria-label="1999-01-05, ',
        content,
    )


def test_tab_index_htmx_fragment_carries_no_inline_script(client_logged):
    DrinkFactory(date=date(1999, 1, 5), stdav=2.5, option="beer")

    response = client_logged.get(reverse("drinks:tab_index"), HTTP_HX_REQUEST="true")
    fragment = response.content.decode("utf-8")

    assert (
        bool(
            re.search(rf'{element("div", "heat-card")}[^>]* id="heat-card">', fragment)
        ),
        re.findall(r"<script[^>]*>", fragment),
    ) == (
        True,
        [
            '<script id="chart-quantity-data" type="application/json">',
            '<script id="chart-consumption-data" type="application/json">',
        ],
    )


def test_tab_index_loads_the_calendar_script_as_a_static_file(client_logged):
    DrinkFactory(date=date(1999, 1, 5), stdav=2.5, option="beer")

    response = client_logged.get(reverse("drinks:tab_index"))
    html = response.content.decode("utf-8")

    assert re.search(r'<script[^>]* src="[^"]*js/calendar\.js"', html)


# TypicalYearChart View
def test_tab_habits_loads_the_typical_year_chart(client_logged):
    # the container fetches itself, so the pooled range never depends on the tab
    response = client_logged.get(reverse("drinks:tab_habits"))
    content = response.content.decode()

    assert (
        bool(
            re.search(
                r'<div id="chart-typical-year-container"'
                rf' hx-get="{reverse("drinks:typical_year")}" hx-trigger="load"',
                content,
            )
        ),
        bool(re.search(r'<div id="typical-year-form"></div>', content)),
    ) == (True, True)


def control_buttons(content: str, controls: str) -> list[tuple[str, str]]:
    """(url, label) of each button from the `controls` row to its panel's end."""
    row = re.search(rf"<div {hook(controls)}>(.*?)</section>", content, re.S)

    assert row, f"no {controls} row rendered"
    return re.findall(r'<button [^>]*hx-get="([^"]*)"[^>]*>([^<]*)</button>', row[1])


def test_tab_habits_renders_the_pooled_range_presets(client_logged):
    # no preset for the header year alone: it is drawn in front already, so pooling
    # it would plot the same twelve months twice
    content = client_logged.get(reverse("drinks:tab_habits")).content.decode()

    assert control_buttons(content, "pool-controls") == [
        ("/drinks/typical_year/all/", "Visi metai"),
        ("/drinks/typical_year/2/", "2 metų"),
        ("/drinks/typical_year/3/", "3 metų"),
        ("/drinks/typical_year/5/", "5 metų"),
        ("/drinks/typical_year/", "Išvalyti"),
    ]


def test_tab_habits_clears_the_pooled_layer_back_to_the_header_year(client_logged):
    content = client_logged.get(reverse("drinks:tab_habits")).content.decode()

    # the bare url is the state the tab opens on: the header year, nothing behind
    url = reverse("drinks:typical_year")
    clear = f'hx-get="{url}" hx-target="#chart-typical-year-container">Išvalyti<'

    # it undoes a Filter, so it sits after the form rather than among the presets
    assert content.index('id="typical-year-form"') < content.find(clear)


def test_typical_year_opens_on_the_header_year_alone(client_logged):
    # the pooled range is a reading to ask for: it loads on a preset or on
    # Filter, never on the first fetch
    DrinkFactory(date=date(1995, 1, 1))
    DrinkFactory(date=date(1999, 1, 1))

    page = client_logged.get(reverse("drinks:typical_year")).content.decode()
    layers = chart_data(page, "typical-year")["layers"]

    assert [layer["label"] for layer in layers] == ["1999"]


def test_typical_year_preset_fills_the_form_with_the_pooled_range(
    client_logged, main_user
):
    main_user.year = 1999
    main_user.save()
    # a year before the range, so the form's own default (the first year) differs
    DrinkFactory(date=date(1997, 1, 1))
    DrinkFactory(date=date(1998, 1, 1))
    DrinkFactory(date=date(1999, 1, 1))

    url = reverse("drinks:typical_year_last", kwargs={"qty": 2})
    content = client_logged.get(url).content.decode()

    assert 'name="year_from" value="1998"' in content
    assert 'name="year_to" value="1999"' in content


def view_today(mocker, today):
    mocker.patch.object(core_kwargs, "date", mocker.Mock(today=lambda: today))


def _sober_days(page):
    return [card for card in stat_cards(page) if card[0] == "Blaivios dienos"]


def _typical_months(page):
    return len(chart_data(page, "typical-year")["layers"][0]["intensity"])


def _compared_months(page):
    return len(chart_data(page, "history")["series"][0]["data"])


def _last_year_averages(page):
    summary = chart_data(page, "summary")
    return (summary["data_ml"][-1], summary["data_alcohol"][-1])


# today the 1st of March 1999: a drink in 1998, two in 1999 up to today, one after
@pytest.mark.parametrize(
    "url, read, expected",
    [
        pytest.param(
            "/drinks/index/",
            _sober_days,
            [("Blaivios dienos", "0", "1999-03-01")],
            id="sober_days",
        ),
        pytest.param("/drinks/typical_year/", _typical_months, 3, id="typical_year"),
        pytest.param("/drinks/compare/1/", _compared_months, 3, id="compare"),
        # 5 Std Av of beer, 1000 ml, over Jan 1 to Mar 1, the 60 days the view reached
        pytest.param(
            "/drinks/history/",
            _last_year_averages,
            (pytest.approx(1000 / 60), 0.05),
            id="history",
        ),
    ],
)
def test_every_figure_stops_at_the_views_today(
    client_logged, mocker, url, read, expected
):
    view_today(mocker, date(1999, 3, 1))
    DrinkFactory(date=date(1998, 1, 1), stdav=2.5)
    DrinkFactory(date=date(1999, 1, 15), stdav=2.5)
    DrinkFactory(date=date(1999, 3, 1), stdav=2.5)
    DrinkFactory(date=date(1999, 4, 10), stdav=2.5)

    assert read(client_logged.get(url).content.decode()) == expected


def test_tab_risk_heavy_panel_leaves_the_threshold_to_its_chart(client_logged):
    content = client_logged.get(reverse("drinks:tab_risk")).content.decode()

    assert re.findall(element("[a-z0-9]+", "panel__subtitle"), content) == []


def test_tab_index_renders_each_explanation_part_as_its_own_paragraph(
    client_logged, main_user, mocker
):
    main_user.year = 1999
    main_user.save()
    view_today(mocker, date(1999, 6, 1))
    DrinkFactory(date=date(1999, 1, 10), stdav=7)
    DrinkFactory(date=date(1998, 1, 10), stdav=7)

    content = client_logged.get(
        reverse("drinks:tab_index"), HTTP_HX_REQUEST="true"
    ).content.decode()

    card = re.search(
        rf"<div {hook('trend-card__label')}>Vartojimo dienos</div>"
        rf'.*?<span {hook("trend-card__info")}[^>]* aria-label="([^"]*)"'
        rf'.*?<span {hook("trend-card__explanation")} role="tooltip">(.*?)</span>',
        content,
        re.S,
    )
    assert card, "no Vartojimo dienos Card with an explanation"
    parts = (
        "1% metų dienų iki šiandien",
        "Kalendorinės dienos, kuriomis užfiksuotas bent vienas vartojimas.",
        ARROW_NOTE,
    )
    assert card[2] == "".join(f"<p>{part}</p>" for part in parts)
    # a label cannot hold markup, so it stays the parts run together
    assert card[1] == " ".join(parts)


# TabData View
@pytest.mark.parametrize(
    "url_name, drink_dates, message",
    [
        pytest.param(
            "drinks:tab_data",
            [date(2020, 1, 2)],
            "1999 metais įrašų nėra.",
            id="data",
        ),
        pytest.param(
            "drinks:tab_history",
            [],
            "Trūksta duomenų. Reikia bent dviejų metų duomenų.",
            id="history",
        ),
        # History runs every year from the first Drink to today: one year is too few
        pytest.param(
            "drinks:tab_history",
            [date(1999, 1, 2)],
            "Trūksta duomenų. Reikia bent dviejų metų duomenų.",
            id="history_of_one_year",
        ),
    ],
)
def test_an_empty_tab_draws_the_paper_notice(
    client_logged, main_user, mocker, url_name, drink_dates, message
):
    view_today(mocker, date(1999, 6, 1))
    main_user.year = 1999
    main_user.save()
    for drink_date in drink_dates:
        DrinkFactory(date=drink_date)

    content = client_logged.get(reverse(url_name)).content.decode("utf-8")

    assert re.search(rf"<div {hook('alert')}>\s*{re.escape(message)}\s*</div>", content)


def test_tab_data_heads_its_columns(client_logged):
    DrinkFactory()

    actual = client_logged.get(reverse("drinks:tab_data")).content.decode("utf-8")

    assert head_cells(actual) == [
        ((), "Data"),
        ((), "Gėrimo tipas"),
        ((), "Kiekis"),
        BIN_HEAD,
    ]


# a Drink row's three cells: its date (the Lead cell's edit link text), its drink
# type and its amount
DRINK_ROW = re.compile(
    lead_text("main__date") + rf"\s*<td {hook('text-left')}>([^<]*)</td>\s*"
    rf"<td {hook('main__figure')}>([^<]*)</td>"
)
# a Drink row's double click, its edit link and its bin
DRINK_ACTS = lead_cell_forms("drinks:update", "drinks:delete")


def _listed(client, drink):
    DrinkFactory(date=date(1999, 1, 2), **drink)
    return client.get(reverse("drinks:tab_data"))


def _posted_new(client, drink):
    data = {"date": "1999-01-02", "option": "beer", **drink}
    return client.post(reverse("drinks:new"), data, follow=True)


def _posted_update(client, drink):
    obj = DrinkFactory(date=date(1999, 3, 3), stdav=5, option="wine")
    data = {"date": "1999-01-02", "option": "beer", **drink}
    return client.post(
        reverse("drinks:update", kwargs={"pk": obj.pk}), data, follow=True
    )


@pytest.mark.parametrize(
    "act, drink, drink_type, figure",
    [
        pytest.param(
            _listed, {"stdav": 47.5, "option": "beer"}, "Alus", "19,0 vnt", id="count"
        ),
        # the unit and rounding rules live in DrinkQuantity.display; this row
        # only pins the template to it
        pytest.param(
            _listed,
            {"stdav": 2.5, "option": "beer", "converted_from_ml": True},
            "Alus",
            "500 ml",
            id="volume",
        ),
        pytest.param(_posted_new, {"stdav": 19}, "Alus", "19,0 vnt", id="new"),
        pytest.param(_posted_update, {"stdav": 0.68}, "Alus", "0,7 vnt", id="update"),
    ],
)
def test_a_drink_draws_its_row_whose_date_and_bin_open_its_forms(
    client_logged, main_user, act, drink, drink_type, figure
):
    select_year(main_user, 1999)
    actual = act(client_logged, drink).content.decode("utf-8")

    pk = models.Drink.objects.get().pk
    assert {"cells": DRINK_ROW.findall(actual), "acts": acts_both_ways(actual)} == {
        "cells": [("1999-01-02", drink_type, figure)],
        "acts": both_ways(DRINK_ACTS(pk)),
    }


def test_tab_data_lists_a_drink_dated_after_today(client_logged, main_user, mocker):
    view_today(mocker, date(1999, 1, 1))
    main_user.year = 1999
    main_user.save()
    DrinkFactory(date=date(1999, 1, 2), stdav=2.5, option="beer")

    page = client_logged.get(reverse("drinks:tab_data")).content.decode()

    assert DRINK_ROW.findall(page) == [("1999-01-02", "Alus", "1,0 vnt")]


# TabHistory View
def test_tab_history_renders_the_summary_chart_data(client_logged):
    DrinkFactory(date=date(1999, 1, 1), stdav=1, option="beer")

    page = client_logged.get(reverse("drinks:tab_history")).content.decode()

    payload = chart_data(page, "summary")

    # the one Drink is in 1999: 200 ml over its 365 days, and 10 g of pure alcohol
    assert payload["categories"][:2] == [1999, 2000]
    assert payload["data_ml"][:2] == pytest.approx([0.54795, 0.0], abs=1e-5)
    assert payload["data_alcohol"][:2] == pytest.approx([0.01, 0.0], abs=1e-5)


def test_tab_history_reads_the_selected_year_and_drink_type(
    client_logged, main_user, mocker
):
    view_today(mocker, date(1999, 6, 1))
    main_user.year = 2000
    main_user.drink_type = "stdav"
    main_user.save()
    DrinkFactory(date=date(1999, 1, 1), stdav=152)

    page = client_logged.get(reverse("drinks:tab_history")).content.decode()
    payload = chart_data(page, "summary")

    # Jun 1 is day 152 of 1999; 2000 is a Coming year, its average a gap
    assert (payload["categories"], payload["data_ml"], payload["unit"]) == (
        [1999, 2000],
        [1.0, None],
        "Std Av",
    )


def page_form(content: str, attribute: str) -> str:
    """The form whose first attribute is `attribute`, from its opening tag to its
    close."""
    form = re.search(rf"<form {attribute}.*?</form>", content, re.S)

    assert form, f"no form with {attribute} rendered"
    return form.group()


def compare_form(content: str) -> str:
    """The year-pair form."""
    return page_form(content, 'id="compare-form"')


def test_tab_history_has_unified_compare_panel(client_logged):
    DrinkFactory()
    DrinkFactory(date=date(1988, 1, 1))

    content = client_logged.get(reverse("drinks:tab_history")).content.decode()

    assert control_buttons(content, "compare-controls") == [
        ("/drinks/compare/2/", "2 metų"),
        ("/drinks/compare/3/", "3 metų"),
        ("/drinks/compare/7/", "7 metų"),
    ]
    assert re.match(
        r'<form id="compare-form"[^>]* hx-post="/drinks/compare/"'
        r' hx-target="#chart-history-container"',
        compare_form(content),
    )
    assert 'id="compare-form-and-chart"' not in content
    assert "chart-compare-two" not in content


@pytest.mark.parametrize(
    "name, kwargs",
    [
        pytest.param("drinks:tab_history", {}, id="history"),
        pytest.param("drinks:compare", {"qty": 2}, id="compare"),
    ],
)
def test_the_compare_form_opens_on_the_selected_year(
    client_logged, main_user, name, kwargs
):
    main_user.year = 1999
    main_user.save()
    DrinkFactory()

    content = client_logged.get(reverse(name, kwargs=kwargs)).content.decode()

    assert re.search(r'<input [^>]*name="year2" value="1999"', compare_form(content))


def test_tab_history_chart_auto_loads_default_comparison(client_logged):
    DrinkFactory()
    DrinkFactory(date=date(1988, 1, 1))

    content = client_logged.get(reverse("drinks:tab_history")).content.decode()

    assert (
        '<div id="chart-history-container" hx-get="/drinks/compare/2/"'
        ' hx-trigger="load">'
    ) in content


def test_tab_history_hides_compare_panel_without_records(client_logged):
    url = reverse("drinks:tab_history")
    response = client_logged.get(url)
    content = response.content.decode("utf-8")

    assert 'id="historical-data"' not in content
    assert 'id="chart-history-container"' not in content
    assert 'id="compare-form"' not in content


# Compare View
def test_compare_data_chart(client_logged):
    DrinkFactory(date=date(1999, 1, 1), stdav=2.5)

    url = reverse("drinks:compare", kwargs={"qty": 2})
    response = client_logged.get(url)
    first = chart_data(response.content.decode(), "history")["series"][0]

    assert first["name"] == 1999
    assert round(first["data"][0], 2) == 16.13


# CompareTwo View
def test_comparetwo_get_renders_the_year_pair_form(client_logged):
    content = client_logged.get(reverse("drinks:compare_two")).content.decode()

    form = compare_form(content)
    assert re.match(r'<form id="compare-form"[^>]* hx-post="/drinks/compare/"', form)
    assert re.search(r'<input [^>]*name="year1"', form)
    assert re.search(r'<input [^>]*name="year2"', form)


# the Tab holds an empty box until this swap, so it is the form's only way in
@pytest.mark.parametrize(
    "answer, form, post, chart",
    [
        pytest.param(
            "/drinks/compare/2/",
            "compare-form",
            "/drinks/compare/",
            "chart-history-container",
            id="compare",
        ),
        pytest.param(
            "/drinks/typical_year/",
            "typical-year-form",
            "/drinks/typical_year/",
            "chart-typical-year-container",
            id="typical_year",
        ),
    ],
)
def test_a_chart_answer_carries_its_form_out_of_band(
    client_logged, answer, form, post, chart
):
    DrinkFactory()

    content = client_logged.get(answer).content.decode()

    assert re.match(
        rf'<form id="{form}"[^>]* hx-post="{post}" hx-target="#{chart}"[^>]*'
        ' hx-swap-oob="true">',
        page_form(content, f'id="{form}"'),
    )


def _series_names(content):
    return [serie["name"] for serie in chart_data(content, "history")["series"]]


def _layer_labels(content):
    return [layer["label"] for layer in chart_data(content, "typical-year")["layers"]]


def _charts_drawn(content):
    return re.findall(r'<script id="chart-([\w-]+)-data"', content)


# a valid post draws its chart where it stands; an invalid one swaps its form in
# place of the form and leaves the chart
@pytest.mark.parametrize(
    "url_name, data, drawn, swap",
    [
        pytest.param(
            "drinks:compare_two",
            {"year1": "1998", "year2": "1999"},
            (_series_names, [1998, 1999]),
            ("", "", False),
            id="compare_two_valid",
        ),
        pytest.param(
            "drinks:typical_year",
            {"year_from": "1998", "year_to": "1999"},
            (_layer_labels, ["Apjungti 1998–1999 m.", "1999"]),
            ("", "", False),
            id="typical_year_valid",
        ),
        pytest.param(
            "drinks:compare_two",
            {"year1": "1999", "year2": "2000"},
            (_charts_drawn, []),
            ("#compare-form", "outerHTML", True),
            id="compare_two_invalid",
        ),
        pytest.param(
            "drinks:typical_year",
            {"year_from": "2005", "year_to": "1999"},
            (_charts_drawn, []),
            ("#typical-year-form", "outerHTML", True),
            id="typical_year_invalid",
        ),
    ],
)
def test_a_chart_form_post_draws_its_chart_or_swaps_its_form(
    client_logged, url_name, data, drawn, swap
):
    DrinkFactory(date=date(1998, 1, 1))
    DrinkFactory(date=date(1999, 1, 1))

    response = client_logged.post(reverse(url_name), data)
    content = response.content.decode()

    read, chart = drawn
    assert (
        read(content),
        response.headers.get("HX-Retarget", ""),
        response.headers.get("HX-Reswap", ""),
        'aria-invalid="true"' in content,
    ) == (chart, *swap)


# a worded button's type, classes and label
WORDED_BUTTON = re.compile(
    r'<button type="(\w+)"[^>]*\sclass="([^"]*\bbutton-secondary\b[^"]*)"[^>]*>'
    r"\s*([^<]*?)\s*<"
)


@pytest.mark.parametrize(
    "url_name, form, buttons",
    [
        pytest.param(
            "drinks:compare_two",
            'id="compare-form"',
            [("submit", "Filtruoti", ("button-primary", "button-secondary"))],
            id="compare",
        ),
        pytest.param(
            "drinks:typical_year",
            'id="typical-year-form"',
            [("submit", "Filtruoti", ("button-primary", "button-secondary"))],
            id="typical_year",
        ),
        pytest.param(
            "drinks:index",
            'hx-post="/drinks/quick_add/"',
            [
                ("submit", "Pridėti", ("button-primary", "button-secondary")),
                ("button", "Daugiau...", ("button-secondary",)),
            ],
            id="quick_add",
        ),
    ],
)
def test_a_page_forms_submit_is_its_primary_button(
    client_logged, url_name, form, buttons
):
    content = client_logged.get(reverse(url_name)).content.decode()

    assert [
        (kind, label, hooks_of(classes, "button-primary", "button-secondary"))
        for kind, classes, label in WORDED_BUTTON.findall(page_form(content, form))
    ] == buttons


# Create/Update
DRINK = {"date": "1999-01-01", "stdav": 0.68, "option": "beer"}
TARGET = {"year": 1999, "quantity": 100, "drink_type": "beer"}


@pytest.mark.parametrize(
    "url, data",
    [
        pytest.param(lambda: reverse("drinks:new"), DRINK, id="new"),
        pytest.param(lambda: reverse("drinks:target_new"), TARGET, id="target_new"),
        pytest.param(_edit_of(DrinkFactory, "drinks:update"), DRINK, id="update"),
        pytest.param(_edit_of(DrinkFactory, "drinks:delete"), {}, id="del"),
        pytest.param(
            _edit_of(DrinkTargetFactory, "drinks:target_update"),
            TARGET,
            id="target_update",
        ),
        pytest.param(
            lambda: reverse("drinks:quick_add"),
            {"date": "1999-01-01", "quantity": 2.5, "option": "beer"},
            id="quick_add",
        ),
    ],
)
def test_a_save_reloads_the_open_tab(client_logged, url, data):
    response = client_logged.post(url(), data, headers={"HX-Request": "true"})

    assert json.loads(response.headers["HX-Trigger"]) == {"reload": {}}


@pytest.mark.parametrize(
    "url_of",
    [
        pytest.param(lambda: "/drinks/new/", id="new"),
        pytest.param(lambda: "/drinks/target/new/", id="target_new"),
        pytest.param(_edit_of(DrinkFactory, "drinks:update"), id="update"),
    ],
)
def test_a_form_posts_to_its_own_url(client_logged, url_of):
    url = url_of()

    content = client_logged.get(url).content.decode()

    assert form_posts_to(content, "generic-form") == url


@pytest.mark.parametrize(
    "url_name, field, value",
    [
        pytest.param("drinks:new", "date", "1998-01-01", id="new"),
        pytest.param("drinks:target_new", "year", "1998", id="target_new"),
    ],
)
def test_a_new_form_opens_on_the_users_year(
    client_logged, main_user, mocker, url_name, field, value
):
    main_user.year = 1998
    main_user.save()
    view_today(mocker, date(2000, 1, 1))

    content = client_logged.get(reverse(url_name)).content.decode()

    assert re.findall(
        rf'<input type="text" name="{field}" value="([^"]*)"', content
    ) == [value]


@pytest.mark.parametrize(
    "converted, expect",
    [
        pytest.param(False, "1.0", id="typed_in_stdav"),
        pytest.param(True, "500.0", id="typed_in_ml"),
    ],
)
def test_update_load_form_prefills_typed_quantity(converted, expect, client_logged):
    # which number the user gets back is DrinkQuantity.value, asserted in
    # tests/lib/test_drink_quantity.py; this only pins the form to it
    p = DrinkFactory(stdav=2.5, option="beer", converted_from_ml=converted)

    url = reverse("drinks:update", kwargs={"pk": p.pk})
    content = client_logged.get(url).content.decode()

    assert re.findall(r'<input\b[^>]*\sname="stdav" value="([^"]*)"', content) == [
        expect
    ]


@pytest.mark.parametrize(
    "url_name, factory",
    [
        pytest.param("drinks:update", DrinkFactory, id="drink_update"),
        pytest.param("drinks:delete", DrinkFactory, id="drink_delete"),
        pytest.param("drinks:target_update", DrinkTargetFactory, id="target_update"),
    ],
)
def test_another_users_object_is_not_found(
    client_logged, second_user, url_name, factory
):
    factory()
    obj = factory(user=second_user)

    response = client_logged.get(reverse(url_name, kwargs={"pk": obj.pk}))

    assert (
        response.status_code,
        PAGE_TITLE.findall(response.content.decode()),
    ) == NOT_FOUND


def _drink(drink_type, quantity):
    return {"date": "1999-01-01", "option": drink_type, "stdav": quantity}


def _target(drink_type, quantity):
    return {"year": "1999", "drink_type": drink_type, "quantity": quantity}


@pytest.mark.parametrize("lang", ["lt", "en"])
@pytest.mark.parametrize("quantity", ["10000,5", "9" * 60])
@pytest.mark.parametrize(
    "url_name, data, field, model",
    [
        pytest.param("drinks:new", _drink, "stdav", models.Drink, id="drink"),
        pytest.param(
            "drinks:target_new", _target, "quantity", models.DrinkTarget, id="target"
        ),
    ],
)
def test_a_quantity_past_the_limit_is_refused_on_its_field(
    client_logged, main_user, url_name, data, field, model, quantity, lang
):
    main_user.journal.lang = lang
    main_user.journal.save()

    response = client_logged.post(reverse(url_name), data("beer", quantity))

    content = response.content.decode()
    assert (
        field_errors(content),
        field_value(content, field),
        model.objects.count(),
    ) == ([(field, quantity_at_most(10000, lang))], quantity, 0)


@pytest.mark.parametrize(
    "drink_type, stdav",
    [pytest.param("beer", 50, id="ml"), pytest.param("stdav", 10_000, id="stdav")],
)
@pytest.mark.parametrize(
    "url_name, data, stored",
    [
        pytest.param(
            "drinks:new",
            _drink,
            lambda: models.Drink.objects.values_list("stdav", flat=True),
            id="drink",
        ),
        pytest.param(
            "drinks:target_new",
            _target,
            lambda: models.DrinkTarget.objects.values_list("quantity", flat=True),
            id="target",
        ),
    ],
)
def test_a_quantity_at_the_limit_is_stored(
    client_logged, url_name, data, stored, drink_type, stdav
):
    client_logged.post(reverse(url_name), data(drink_type, "10000"))

    assert list(stored()) == [stdav]


@time_machine.travel("1999-01-02")
def test_a_drink_at_the_limit_is_drawn_on_the_index(client_logged, main_user):
    select_year(main_user, 1999)
    DrinkFactory(date=date(1999, 1, 1), option="stdav", stdav=10_000)

    content = client_logged.get(reverse("drinks:index")).content.decode()

    assert stat_card_figures(content)["Std vnt."] == "10000"


# Drink Delete
def test_view_drinks_delete_load_form(client_logged):
    p = DrinkFactory(date=date(1999, 2, 3), stdav=2.5, option="beer")

    url = reverse("drinks:delete", kwargs={"pk": p.pk})
    response = client_logged.get(url, {})
    actual = response.content.decode()

    assert form_posts_to(actual, "delete-form") == url
    assert delete_question(actual) == ["1999-02-03, beer, 500ml"]


@pytest.mark.parametrize(
    "owner_of, left",
    [
        pytest.param(lambda main, _: main, ["kept"], id="own"),
        pytest.param(lambda _, second: second, ["kept", "posted"], id="another_users"),
    ],
)
def test_a_delete_removes_only_the_users_own_drink(
    client_logged, main_user, second_user, owner_of, left
):
    kept = DrinkFactory(user=main_user)
    obj = DrinkFactory(user=owner_of(main_user, second_user))
    names = {kept.pk: "kept", obj.pk: "posted"}

    client_logged.post(reverse("drinks:delete", kwargs={"pk": obj.pk}))

    drinks = models.Drink.objects.order_by("pk")
    assert [names[drink.pk] for drink in drinks] == left


# Target Create/Update
@pytest.mark.parametrize(
    "url",
    [
        pytest.param(lambda: reverse("drinks:target_new"), id="new"),
        pytest.param(
            lambda: reverse(
                "drinks:target_update", kwargs={"pk": DrinkTargetFactory().pk}
            ),
            id="update",
        ),
    ],
)
def test_target_saves_the_quantity_in_std_av(client_logged, url):
    data = {"year": 1999, "quantity": 750, "drink_type": "wine"}
    client_logged.post(url(), data)

    actual = models.DrinkTarget.objects.get()
    assert (actual.drink_type, actual.quantity) == ("wine", 8)


@pytest.mark.parametrize(
    "drink_type, expect",
    [
        ("beer", 500.0),
        ("wine", 750.0),
        ("vodka", 1000.0),
        ("stdav", 1.0),
    ],
)
def test_target_update_load_form_convert_quantity(drink_type, expect, client_logged):
    p = DrinkTargetFactory(quantity=expect, drink_type=drink_type)

    url = reverse("drinks:target_update", kwargs={"pk": p.pk})
    content = client_logged.get(url).content.decode()

    assert form_posts_to(content, "generic-form") == url
    assert field_value(content, "quantity") == f"{expect}"


# SelectDrink View
def test_select_drink_stores_the_drink_type_on_its_way_to_the_index(client_logged):
    url = reverse("drinks:set_drink_type", kwargs={"drink_type": "wine"})
    response = client_logged.get(url)

    assert (response.status_code, response.url, User.objects.first().drink_type) == (
        302,
        reverse("drinks:index"),
        "wine",
    )


def test_select_drinks_undeclared_drink_type_is_not_found(main_user, client_logged):
    main_user.drink_type = "wine"
    main_user.save()

    url = reverse("drinks:set_drink_type", kwargs={"drink_type": "xxx"})
    response = client_logged.get(url)

    assert response.status_code == 404
    assert User.objects.first().drink_type == "wine"


def test_select_drink_htmx_reloads_the_tab(client_logged):
    url = reverse("drinks:set_drink_type", kwargs={"drink_type": "wine"})
    response = client_logged.get(url, HTTP_HX_REQUEST="true")

    assert (
        response.status_code,
        json.loads(response.headers["HX-Trigger"]),
        User.objects.first().drink_type,
    ) == (204, {"reload": {}}, "wine")


def _typical_year_last(view):
    return view.get(view.request)


def _typical_year_post(view):
    form = SimpleNamespace(cleaned_data={"year_from": 1998, "year_to": 1999})
    return view.form_valid(form)


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            lambda rf, u: view_for(rf, u, views.TabIndex).get_context_data(), id="index"
        ),
        pytest.param(
            lambda rf, u: view_for(rf, u, views.TabHabits).get_context_data(),
            id="habits",
        ),
        pytest.param(
            lambda rf, u: view_for(rf, u, views.TabTrends).get_context_data(),
            id="trends",
        ),
        pytest.param(
            lambda rf, u: view_for(rf, u, views.TabRisk).get_context_data(), id="risk"
        ),
        pytest.param(
            lambda rf, u: view_for(rf, u, views.TabData).get_queryset(), id="data"
        ),
        pytest.param(
            lambda rf, u: _typical_year_last(
                view_for(rf, u, views.TypicalYearChart, qty=3)
            ),
            id="typical_year_last",
        ),
        pytest.param(
            lambda rf, u: _typical_year_post(view_for(rf, u, views.TypicalYearChart)),
            id="typical_year_post",
        ),
        pytest.param(
            lambda rf, u: view_for(rf, u, views.Compare, qty=1).get_context_data(),
            id="compare",
        ),
        pytest.param(
            lambda rf, u: forms.DrinkTargetForm(user=u, today=date(2025, 1, 1)),
            id="target_form",
        ),
        pytest.param(
            lambda rf, u: forms.DrinkCompareForm(user=u, today=date(2025, 1, 1)),
            id="compare_form",
        ),
    ],
)
def test_a_user_with_no_year_raises(rf, main_user, call):
    main_user.year = None

    with pytest.raises(ValueError, match="has no year"):
        call(rf, main_user)


def test_tab_data_draws_its_table_shell(client_logged):
    DrinkFactory()

    actual = client_logged.get(reverse("drinks:tab_data")).content.decode("utf-8")

    assert re.search(
        element("table", "main", "striped", "hover", "sticky-table"), actual
    )
