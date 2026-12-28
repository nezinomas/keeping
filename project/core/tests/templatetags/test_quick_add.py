import re

import pytest
import time_machine
from django.urls import include, path, reverse

from ...add_actions import ADD_ACTIONS, AddAction
from ...context import yday
from ..utils import (
    count_queries,
    hook,
    named_groups,
    own_adds,
    phone_pair,
    render_cotton,
    split_class,
)

# a page's context may hold each of these, which a pill without one never reads
PAGE = {
    "url": "/url/",
    "tab": "data",
    "action": "income",
    "pk": 9,
    "open_tab": "open_tab",
    "short": "short",
    "row": {"url": "/row/", "label": "row", "short": "row"},
}

# the sample actions' addresses: core's own, and one naming an object and a Tab
urlpatterns = [
    path("", include("project.core.urls")),
    path("<int:pk>/new/<slug:tab>/", lambda request: None, name="sample"),
]


@pytest.fixture
def sample_actions(monkeypatch, settings):
    settings.ROOT_URLCONF = __name__
    rows = {
        "form": AddAction("core:modal_image", "Pridėti", short="Trumpas"),
        "page": AddAction("core:modal_image", "Eiti", page=True),
        "wordy": AddAction("core:modal_image", "Ilgas"),
        "tabbed": AddAction("sample", "Įrašas", tab="index"),
        "grouped": AddAction("core:modal_image", "Sąrašo", group="line"),
    }
    for key, row in rows.items():
        monkeypatch.setitem(ADD_ACTIONS, key, row)


@pytest.mark.parametrize(
    "marks, shown",
    [
        ("", ""),
        (' tab="types"', "x-show=\"tab === 'types'\" x-cloak "),
    ],
    ids=["unmarked", "tab"],
)
@pytest.mark.parametrize(
    "component, naming, tag, label, attrs",
    [
        pytest.param(
            "pill",
            'action="form"',
            "button",
            "Pridėti",
            'type="button" {shown}hx-get="/modal/image/" hx-target="#mainModal" '
            'hx-sync="this:drop"',
            id="pill-action",
        ),
        pytest.param(
            "pill",
            'action="form" short',
            "button",
            "Trumpas",
            'type="button" {shown}hx-get="/modal/image/" hx-target="#mainModal" '
            'hx-sync="this:drop"',
            id="pill-short",
        ),
        # the Launcher lists it too, so a phone's sheet hides the pill's copy
        pytest.param(
            "pill",
            'action="grouped"',
            "button",
            "Sąrašo",
            'type="button" {shown}data-listed hx-get="/modal/image/" '
            'hx-target="#mainModal" hx-sync="this:drop"',
            id="pill-listed",
        ),
        # a queue per Tab: one on the pill would drop a press made on another Tab
        pytest.param(
            "pill",
            'action="tabbed" :pk="7" open_tab',
            "button",
            "Įrašas",
            'type="button" {shown}data-url="/7/new/TAB/" '
            "@click=\"htmx.ajax('GET', $el.dataset.url.replace('TAB', tab), "
            "{{source: $el, target: '#mainModal'}})\" "
            ':hx-sync="`#tab-${{tab}}:drop`"',
            id="pill-on-the-open-tab",
        ),
        pytest.param(
            "link",
            'action="page"',
            "a",
            "Eiti",
            '{shown}href="/modal/image/"',
            id="link-action",
        ),
    ],
)
def test_a_quick_add_pill_or_link_draws_its_one_element(
    sample_actions, component, naming, tag, label, attrs, marks, shown
):
    source = (
        f"<c-quick-add.{component} {naming}{marks}>Naujas</c-quick-add.{component}>"
    )

    content = render_cotton(source, **PAGE)

    assert [
        (found_tag, *split_class(found_attrs, "quick-add__pill"), text)
        for found_tag, found_attrs, text in re.findall(
            r"<(button|a)\b([^>]*)>(.*?)</\1>", content, re.S
        )
    ] == [(tag, ("quick-add__pill",), f" {attrs.format(shown=shown)}", label)]


@pytest.mark.parametrize("component", ["pill", "link"])
def test_a_quick_add_pill_or_link_without_an_action_fails_loudly(component):
    source = f'<c-quick-add.{component} url="/url/">Naujas</c-quick-add.{component}>'

    with pytest.raises(ValueError, match="the template value action is empty"):
        render_cotton(source, **PAGE)


def test_an_unknown_add_action_key_raises():
    with pytest.raises(KeyError, match="^'missing'$"):
        render_cotton('<c-quick-add.pill action="missing" />', **PAGE)


@pytest.mark.parametrize(
    "component, naming, message",
    [
        pytest.param(
            "pill",
            'action="page"',
            "the add-action page opens a page: draw it as a link",
            id="page_row",
        ),
        pytest.param(
            "link",
            'action="form"',
            "the add-action form opens a form: draw it as a pill",
            id="form_row",
        ),
        pytest.param(
            "pill",
            'action="form" url="/url/"',
            "the add-action form has its own url: pass no other",
            id="both",
        ),
        pytest.param(
            "link",
            'action="page" url="/url/"',
            "the add-action page has its own url: pass no other",
            id="link_both",
        ),
        pytest.param(
            "pill",
            'action="wordy" short',
            "the add-action wordy has no short word",
            id="no_short",
        ),
    ],
)
def test_a_wrongly_named_add_action_fails_naming_it(
    sample_actions, component, naming, message
):
    source = f"<c-quick-add.{component} {naming} />"

    with pytest.raises(ValueError, match=message):
        render_cotton(source, **PAGE)


def test_the_attrs_land_on_the_bar_root():
    content = render_cotton('<c-quick-add id="x">slot</c-quick-add>')

    assert re.search(rf'<div {hook("quick-add")} id="x">', content)


def test_the_slot_follows_the_year_rule_inside_the_pills():
    content = render_cotton("<c-quick-add><i>slot</i></c-quick-add>")

    assert re.search(
        rf"<div {hook('year-rule')}[^>]*>(?:(?!</div>).)*</div>\s*"
        rf"<div {hook('quick-add__pills')}><i>slot</i></div>",
        content,
        re.S,
    )


@pytest.mark.parametrize(
    "source, expected",
    [
        pytest.param(
            '<c-quick-add><c-slot name="sheet"><form></form></c-slot></c-quick-add>',
            "<form></form>",
            id="sheet",
        ),
        pytest.param("<c-quick-add>slot</c-quick-add>", "", id="no_sheet"),
    ],
)
def test_the_sheet_slot_sits_above_the_bar(source, expected):
    content = render_cotton(source, sheet="<p>the page's own</p>")
    above_the_bar = re.search(
        rf"<div {hook('quick-add')}[^>]*>(.*?)<div {hook('quick-add__bar')}>",
        content,
        re.S,
    )

    assert above_the_bar.group(1).strip() == expected


@pytest.mark.django_db
@pytest.mark.parametrize(
    "today, year, expect",
    [
        pytest.param("1999-02-03", 1999, ("34", "365", "34-oji", "365"), id="today"),
        pytest.param("1999-01-01", 1999, ("1", "365", "1-oji", "365"), id="first"),
        pytest.param("1999-12-31", 1999, ("365", "365", "365-oji", "365"), id="last"),
        pytest.param("1999-02-03", 1996, ("366", "366", "", "366"), id="past_leap"),
        pytest.param("1999-02-03", 2000, ("0", "366", "", "366"), id="coming"),
    ],
)
def test_the_bar_draws_the_year_it_shows(fake_request, today, year, expect):
    fake_request.user.year = year
    with time_machine.travel(today):
        content = render_cotton("<c-quick-add />", **yday(fake_request))

    rules = re.findall(
        rf'<div {hook("year-rule")} style="--day: (\d+); --days: (\d+)">(.*?)</div>',
        content,
        re.S,
    )
    day = rf"<span {hook('year-rule__day')}><b>([^<]*)</b> diena</span>"
    length = rf"<span {hook('year-rule__length')}>(\d+)</span>"
    parts = rf"\s*(?:{day})?\s*<span {hook('year-rule__rest')}>{length}</span>\s*"

    assert [
        (gone, days, *label_and_length)
        for gone, days, rule in rules
        for label_and_length in re.findall(rf"\A{parts}\Z", rule)
    ] == [expect]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "page, drink",
    [
        pytest.param("drinks:index", ("data-url", "/drinks/TAB/new/"), id="drinks"),
        pytest.param(
            "bookkeeping:tab_days", ("hx-get", "/drinks/index/new/"), id="month"
        ),
    ],
)
def test_the_launcher_lists_the_add_actions_by_group(client_logged, page, drink):
    content = client_logged.get(reverse(page)).content.decode()
    launcher = re.search(r'<dialog id="launcher".*?</dialog>', content, re.S)
    row = (
        rf'<button type="button" {hook("launcher__row")}'
        r' (hx-get|data-url)="([^"]*)"[^>]*>([^<]*)</button>'
    )

    assert [
        (named, name, re.findall(row, rows))
        for named, name, rows in named_groups(
            launcher[0] if launcher else "", "launcher__group", "launcher__heading"
        )
    ] == [
        (
            True,
            "Įrašą",
            [
                ("hx-get", "/expenses/new/", "Išlaidas"),
                (*drink, "Gėrimą"),
                ("hx-get", "/incomes/new/", "Pajamas"),
                ("hx-get", "/transactions/new/", "Pervedimą"),
                ("hx-get", "/savings/new/", "Taupymą"),
                ("hx-get", "/debts/lend/new/", "Paskolinti"),
                ("hx-get", "/debts/borrow/new/", "Pasiskolinti"),
            ],
        ),
        (
            True,
            "Sąrašo eilutę",
            [
                ("hx-get", "/accounts/new/", "Sąskaitą"),
                ("hx-get", "/incomes/type/new/", "Pajamų rūšį"),
                ("hx-get", "/expenses/type/new/", "Išlaidų rūšį"),
                ("hx-get", "/expenses/name/new/", "Išlaidų pavadinimą"),
                ("hx-get", "/savings/type/new/", "Fondą"),
                ("hx-get", "/counts/type/new/", "Skaitiklį"),
            ],
        ),
    ]


def test_the_launcher_says_what_it_takes():
    content = render_cotton("<c-quick-add />")

    assert (
        re.findall(
            rf'<button type="button" {hook("quick-add__launch")}([^>]*)>([^<]*)'
            r"<kbd([^>]*)>([^<]*)</kbd>",
            content,
        ),
        re.findall(r'<dialog id="launcher"[^>]* aria-label="([^"]*)"', content),
        re.findall(rf"<p {hook('launcher__title')}>([^<]*)</p>", content),
        re.findall(r'<input type="text" class="[^"]*"([^>]*)>', content),
        re.findall(rf"<p {hook('launcher__foot')}>([^<]*)</p>", content),
    ) == (
        [
            (
                ' aria-haspopup="dialog" aria-keyshortcuts="Control+K Meta+K"',
                "Pridėti",
                ' aria-hidden="true"',
                "Ctrl K",
            )
        ],
        ["Ką pridėti?"],
        ["Ką pridėti?"],
        [' autocomplete="off" placeholder="Ką pridėti?" aria-label="Ką pridėti?"'],
        ["Rašykite, kad atrinktumėte · ↵ atidaro · Esc uždaro"],
    )


IMPORT = ("a", "", False, "/expenses/import/", "Importuoti čekį")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "page, pills",
    [
        pytest.param(
            "savings:index",
            [
                ("button", "savings", True, "/savings/new/", "Pridėti taupymą"),
                ("button", "funds", True, "/savings/type/new/", "Pridėti fondą"),
                ("button", "pensions", False, "/pensions/new/", "Pridėti įmoką"),
                (
                    "button",
                    "pension_funds",
                    False,
                    "/pensions/type/new/",
                    "Pridėti II pakopos fondą",
                ),
            ],
            id="a_tabs_and_listed",
        ),
        pytest.param(
            "bookkeeping:tab_days",
            [
                ("button", "", True, "/expenses/new/", "Išlaidos"),
                IMPORT,
                ("button", "", True, "/incomes/new/", "Pajamos"),
                ("button", "", True, "/savings/new/", "Taupymas"),
                ("button", "", True, "/transactions/new/", "Pervedimai"),
                ("button", "", True, "/drinks/index/new/", "Gertynės"),
            ],
            id="month_imports_a_receipt",
        ),
        pytest.param(
            "expenses:index",
            [
                IMPORT,
                ("button", "", True, "/expenses/new/", "Pridėti išlaidas"),
                (
                    "button",
                    "types",
                    True,
                    "/expenses/type/new/",
                    "Pridėti išlaidų rūšį",
                ),
                (
                    "button",
                    "types",
                    True,
                    "/expenses/name/new/",
                    "Pridėti išlaidų pavadinimą",
                ),
            ],
            id="expenses_import_a_receipt",
        ),
    ],
)
def test_the_plus_sheet_draws_the_pages_own_adds_before_the_groups(
    client_logged, page, pills
):
    content = client_logged.get(reverse(page)).content.decode()

    assert own_adds(content) == [(True, "Šiame puslapyje", pills)]


OWN_PILL = (
    '<c-slot name="quick"><button class="quick-add__pill">Savas</button></c-slot>'
)


@pytest.mark.parametrize(
    "slots, controls, second",
    [
        pytest.param("", 0, (False, "/drinks/index/new/", "Gėrimai"), id="neither"),
        pytest.param(
            '<c-slot name="controls"><i></i></c-slot>',
            1,
            (False, "/drinks/index/new/", "Gėrimai"),
            id="controls",
        ),
        pytest.param(OWN_PILL, 0, (True, "", "Savas"), id="own_quick_pill"),
    ],
)
def test_a_bar_keeps_a_phones_pair_and_its_pages_controls(slots, controls, second):
    content = render_cotton(
        f"<c-quick-add>{slots}</c-quick-add>", controls="page's", quick="page's"
    )

    assert (
        len(re.findall(rf"<div {hook('quick-add__controls')}><i></i></div>", content)),
        len(re.findall(rf"<div {hook('quick-add__controls')}>", content)),
        phone_pair(content),
    ) == (controls, controls, [(False, "/expenses/new/", "Išlaidos"), second])


@pytest.mark.django_db
def test_the_bars_queries_do_not_grow_with_its_pills():
    pill = '<c-quick-add.pill action="{}" />'
    keys = ["expense", "income", "saving", "transaction", "drink", "account"]
    one, six = (
        f"<c-quick-add>{''.join(map(pill.format, some))}</c-quick-add>"
        for some in (keys[:1], keys)
    )

    counts = [count_queries(lambda bar=bar: render_cotton(bar)) for bar in (one, six)]

    assert counts == [0, 0]


def test_a_bar_given_no_open_tab_opens_no_row_for_it():
    content = render_cotton("<c-quick-add />", **PAGE)

    assert re.findall(r'data-url="([^"]*)"', content) == []
