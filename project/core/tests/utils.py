import json
import re
from decimal import Decimal
from operator import truediv

import pytest
from django.contrib.sessions.middleware import SessionMiddleware
from django.db import IntegrityError, connection
from django.template import engines
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django_cotton.compiler_regex import CottonCompiler
from hypothesis import strategies as st

PICKER_SCRIPT = r'<script[^>]*src="[^"]*/js/([a-z]+-picker\.js)"'
STICKY_HEADERS = r'<script nonce="[^"]*" src="/static/js/sticky-table-headers.js">'


def edit_row_opening(url=r'[^"]*'):
    """The start tag of a list row whose double-click opens `url` in the modal.
    Its fixed text holds no regex character: given a url it is a literal, called
    bare a pattern of any url, and given `ANY_URL` a pattern capturing it."""
    return (
        f'<tr hx-get="{url}" hx-trigger="dblclick" hx-target="#mainModal"'
        ' hx-sync="this:drop"'
    )


ANY_URL = r'([^"]*)'
ROW = re.compile(edit_row_opening(ANY_URL) + r"[^>]*>(.*?)</tr>", re.DOTALL)
# (class, text) of each header cell
HEAD_CELL = re.compile(r'<th(?: class="([^"]*)")?>([^<]*)</th>')
# the classes of a header cell the skin reads: its column's role; the old columns'
# only for their absence (core-live-fixes 58)
HEAD_HOOKS = ("main__name", "main__fold", "bin-cell", "edit-col", "delete-col")
# the head over a table's bins: blank
BIN_HEAD = (("bin-cell",), "")


def head_cells(content):
    """(hooks, text) of each header cell, its hooks those of HEAD_HOOKS it carries."""
    return [
        (hooks_of(classes, *HEAD_HOOKS), text)
        for classes, text in HEAD_CELL.findall(content)
    ]


def hook(name):
    """A class attribute holding `name` as one of its classes, in any order."""
    return rf'class="(?:[^"]*\s)?{name}(?:\s[^"]*)?"'


# the dialog a row's Image button opens, closed
IMAGE_MODAL = re.compile(
    rf'<dialog id="(imgModalContainer)" {hook("modal")}>\s*'
    rf'<div id="(imgModal)" {hook("modal-dialog")}></div>\s*</dialog>'
)
# a Sort control's pick: its id, aria-pressed, url, target and label
SORT_PICK = re.compile(
    rf'<button type="button" {hook("sort-control__pick")} id="([^"]*)"'
    r' aria-pressed="([^"]*)" hx-get="([^"]*)" hx-target="([^"]*)">([^<]*)</button>'
)


# a Sort header's button: its id, direction, url, target and label
SORT_TH_BUTTON = (
    rf'<button type="button" {hook("sort-th")} id="([^"]*)" data-sort="([^"]*)"'
    r' hx-get="([^"]*)" hx-target="([^"]*)" hx-sync="#tab_content:replace">'
    r"([^<]*)</button>"
)


# the notice of a search that finds no row
NOTHING_FOUND = rf"<div {hook('alert')}>\s*Nieko nerasta\s*</div>"

# (url, the element its answer swaps, its search box's name) of each search form
SEARCH_FORM = re.compile(
    r'id="search-form"\s+hx-get="([^"]*)"\s+hx-target="([^"]*)"[^>]*>\s*'
    rf'<div {hook("search-form__field")}[^>]*>\s*<input type="search" name="(\w+)"'
)


# a figure cell's state and text: (data-cell, the figure drawn)
FIGURE_STATE = rf'<td {hook("main__figure")} data-cell="(\w*)">([^<]*)</td>'
# a figure cell that draws a figure, up to its text
FILLED_FIGURE = rf'<td {hook("main__figure")} data-cell="">'
# a figure cell in the empty state, up to its text: the caller appends the text
EMPTY_FIGURE = rf'<td {hook("main__figure")} data-cell="empty">'


def element(tag, *hooks):
    """The start of a `<tag` carrying each of `hooks` as one of its classes, in any
    order: the caller writes what follows, its other attributes and the `>`."""
    return rf"<{tag}\b" + "".join(rf"(?=[^>]*\s{hook(name)})" for name in hooks)


# `js/modal.js`'s lines for a save with no clear answer, for one the server refused, and
# for a form or an image that did not open
UNSURE = "Nežinia, ar išsaugota. Prieš bandydami dar kartą patikrinkite sąrašą."
NOT_SAVED = "Nepavyko išsaugoti. Bandykite dar kartą."
NOT_OPENED = "Nepavyko atidaryti. Bandykite dar kartą."
# what a page and a modal form hold hidden, for `js/modal.js` to show once a save is
# refused for its token
STALE = "Perkraukite puslapį ir bandykite dar kartą"
STALE_LINE = (
    element("div", "alert-danger", "modal-stale")
    + rf'(?=[^>]*\srole="alert")(?=[^>]*\shidden\b)[^>]*><strong>{STALE}</strong></div>'
)


def form_alerts(content):
    """The text of each non-field error a form draws, its hidden line left out."""
    return re.findall(
        element("div", "alert", "alert-danger")
        + r"(?![^>]*\shidden\b)[^>]*>\s*<strong>([^<]*)</strong>\s*</div>",
        content,
    )


# a figure cell: its start tag, then its text up to the whitespace before its end tag
FIGURE_CELL = re.compile(
    "(" + element("td", "main__figure") + r"[^>]*>)(.*?)\s*</td>", re.S
)
# whitespace outside an attribute's quoted value: an even count of quotes follows it
BETWEEN_ATTRIBUTES = re.compile(r'\s+(?=(?:[^"]*"[^"]*")*[^"]*$)')


def flat_figure_cells(content):
    """`content` with each figure cell on one line, as a pin reads it: the line breaks
    `figure_cell.html` draws between its start tag's attributes and after its text
    read away; each attribute's value and the text itself read as drawn."""

    def flat(cell):
        start = re.sub(" >$", ">", BETWEEN_ATTRIBUTES.sub(" ", cell[1]))
        return f"{start}{cell[2]}</td>"

    return FIGURE_CELL.sub(flat, content)


def lead_content(text=r"([^<]*)"):
    """A Lead cell's content inside its `<td>`, up to its edit link's `text`, captured
    by default. The caller writes what follows the link."""
    return rf'<button type="button" {hook("lead-cell__link")}[^>]*>{text}</button>'


def lead_link(cell_hook, text=r"([^<]*)"):
    """A Lead cell up to its edit link's `text`, captured by default: the cell a
    `<td>` whose one attribute, its class, holds `cell_hook`, or each hook of a tuple
    of them, in any order; a bare `<td>` when it is "". The caller writes what follows
    the link."""
    hooks = (cell_hook,) if isinstance(cell_hook, str) else cell_hook
    holds = "".join(rf'(?=(?:[^"]*\s)?{name}[\s"])' for name in hooks if name)
    cell = f'<td class="{holds}[^"]*">' if holds else "<td>"
    return rf"{cell}\s*{lead_content(text)}"


def lead_text(cell_hook, text=r"([^<]*)"):
    """A Lead cell, its edit link's `text` captured by default, up to the end of the
    cell."""
    return lead_link(cell_hook, text) + r"(?:(?!</td>)[\s\S])*</td>"


def lead_cell_forms(update_name, delete_name=""):
    """A row whose Lead cell opens its edit form, as its double click, and its Bin
    cell, when the row has a `delete_name`, the delete one: what `row_acts` reads."""

    def forms(pk):
        update = reverse(update_name, args=[pk])
        acts = [(update, EDIT)]
        if delete_name:
            acts.append((reverse(delete_name, args=[pk]), DELETE))
        return [(update, acts)]

    return forms


def hooks_of(classes, *meant):
    """The classes of a captured `class="…"` value a test means, sorted."""
    return tuple(sorted(set(classes.split()) & set(meant)))


def split_class(attrs, *meant):
    """(the hooks of `meant` an element's class holds, its other attributes)."""
    found = re.search(r'\sclass="([^"]*)"', attrs)
    classes = found[1] if found else ""
    return hooks_of(classes, *meant), re.sub(r'\s+class="[^"]*"', "", attrs)


# the classes a paper table's shell carries by default; an app's own table adds its
# hook
PAPER_TABLE_HOOKS = ("hover", "main", "sticky-table", "striped")


def table_shells(*meant):
    """A reader of each table's (hooks of `meant` its class holds, its other
    attributes)."""

    def read(content):
        tables = re.findall(r"<table\b([^>]*)>", content)
        return [split_class(attrs, *meant) for attrs in tables]

    return read


# the months as the app names them, January first
MONTH_NAMES = [
    "Sausis",
    "Vasaris",
    "Kovas",
    "Balandis",
    "Gegužė",
    "Birželis",
    "Liepa",
    "Rugpjūtis",
    "Rugsėjis",
    "Spalis",
    "Lapkritis",
    "Gruodis",
]


# the navbar alone, for a test of its links the page's other links would muddle
MAIN_NAV = re.compile(r'<nav id="main-nav">(.*?)</nav>', re.S)


def divider(classes):
    """The month divider a row's class carries, "" on a row that starts no month."""
    return " ".join(hooks_of(classes, "table-group-divider"))


# an old edit or delete column's button: read so a row drawing one fails
ROW_BUTTON = re.compile(
    rf"<td {hook('(edit-col|delete-col)')}>\s*"
    r'<a role="button" hx-get="([^"]*)" hx-target="#mainModal"'
)


# the titles of a row's two acts
EDIT = "Redaguoti"
DELETE = "Trinti"
# a row's act, its Lead cell's edit link or its Bin cell's bin: the url it opens, its
# title
ROW_ACT = re.compile(
    rf'<button type="button" {hook("(?:lead-cell__link|bin-cell__bin)")} hx-get="([^"]*)"'
    r' hx-target="#mainModal" hx-sync="this:drop"'
    r' hx-on:dblclick="event.stopPropagation\(\)" title="([^"]*)"'
)


def row_acts(content):
    """(the url a double click opens, [(url, label) of each act anywhere in the row,
    then (column, url) of each old button]) of each row: the whole `<tr>`, so
    `placed_acts` beside it pins each act to its cell."""
    return [
        (url, ROW_ACT.findall(cells) + ROW_BUTTON.findall(cells))
        for url, cells in ROW.findall(content)
    ]


# a row's cell, whole: a list row's cell holds no other cell
ROW_CELL = re.compile(r"<td\b(?:(?!</td>)[\s\S])*</td>")
BIN_CELL = re.compile(rf"<td {hook('bin-cell')}>[\s\S]*")


def first_cell(cells):
    """The first cell of a row's `cells`."""
    return ROW_CELL.findall(cells)[0]


def last_cell(cells):
    """The last cell of a row's `cells`."""
    return ROW_CELL.findall(cells)[-1]


def placed_acts(content, lead=0):
    """`row_acts`, read from two cells alone: the edit links of each row's Lead cell,
    its column `lead`, then the bins of its last cell, when that is a Bin cell."""
    return [
        (
            url,
            _titled(ROW_CELL.findall(cells)[lead], EDIT)
            + _titled("".join(BIN_CELL.findall(last_cell(cells))), DELETE),
        )
        for url, cells in ROW.findall(content)
    ]


def _titled(cell, title):
    """The acts of a `cell` whose title is `title`."""
    return [act for act in ROW_ACT.findall(cell) if act[1] == title]


# a table holding no other: an opened day's list, not the Day table around it
INNER_TABLE = re.compile(r"<table\b(?:(?!<table\b)[\s\S])*?</table>")


def row_widths(content):
    """The number of columns the rows of each table with a Bin cell span, head and
    foot included, each different number once."""
    return [
        sorted({_row_width(row) for row in re.split(r"<tr\b", table)[1:]})
        for table in INNER_TABLE.findall(content)
        if re.search(rf"<t[hd] {hook('bin-cell')}", table)
    ]


def _row_width(row):
    cells = re.findall(r"<t[hd]\b([^>]*)>", row)
    return sum(
        int("".join(re.findall(r'colspan="(\d+)"', attrs)) or 1) for attrs in cells
    )


def acts_both_ways(content, arrange=list, lead=0):
    """A page's rows' acts read across the whole row and from their own cells alone,
    each put in order by `arrange`, and the tables whose rows span unequal widths: a row
    drawing its edit link in its Lead cell, its bin in its last cell and no other control
    reads as `both_ways` of its acts."""
    return {
        "row": arrange(row_acts(content)),
        "own cells": arrange(placed_acts(content, lead)),
        "uneven": [widths for widths in row_widths(content) if len(widths) > 1],
    }


def both_ways(acts):
    """What `acts_both_ways` reads of rows whose acts are `acts`."""
    return {"row": acts, "own cells": acts, "uneven": []}


def clean_content(rendered):
    return str(rendered).replace("\n", "").replace("\t", "").replace("  ", "")


PAGE_TITLE = re.compile(r"<title>([^<]*)</title>")
# what a page the user may not open answers: its status and page title
NOT_FOUND = (404, ["Nerasta"])

# (value, " selected" or "", label) of each option
OPTIONS = re.compile(r'<option value="([^"]*)"( selected)?>([^<]*)</option>')


def parts_in_order(content, parts):
    """The names of `parts` whose pattern `content` holds, in the order it holds
    them."""
    found = sorted(
        (match.start(), name)
        for name, pattern in parts.items()
        if (match := re.search(pattern, content))
    )
    return [name for _, name in found]


def chart_data(content: str, chart: str) -> dict:
    """The JSON a chart's `chart-<chart>-data` script carries."""
    match = re.search(
        rf'<script id="chart-{chart}-data" type="application/json">(.*?)</script>',
        content,
        re.S,
    )

    assert match, f"no data script rendered for the {chart} chart"
    return json.loads(match.group(1))


def tab_fragment(client, url):
    """A tab's fragment, as htmx asks for it."""
    return client.get(url, headers={"HX-Request": "true"}).content.decode()


# an inherited sync: a GET under it replaces one into the tab panel still in flight
TAB_CONTENT_SYNC = 'hx-sync:inherited="#tab_content:replace"'
# an htmx attribute that writes: one under a sync would join its queue of GETs
WRITES = re.compile(r"hx-(?:post|put|patch|delete)=")

# the page's own stylesheet: a library's lies outside css/ or has no .min
BUNDLE = re.compile(r'<link\b[^>]*\shref="/static/css/[^"]*\.min\.css[^>]*>')
ONE_BUNDLE = ['<link rel="stylesheet" href="/static/css/main.min.css">']


def bundles(content):
    """The whole tag of each link to a bundle in `content`, in order."""
    return BUNDLE.findall(content)


PAPER_PARTS = ("bundle", "subnav", "quick-add", "sticky headers", "tab panel")


def paper_page_parts(content):
    """Whether `content` holds each part only a whole paper page draws."""
    holds = (
        bundles(content) == ONE_BUNDLE,
        bool(re.search(rf"<nav {hook('subnav')} {TAB_CONTENT_SYNC}>", content)),
        bool(re.search(rf"<div {hook('quick-add')}", content)),
        bool(re.search(STICKY_HEADERS, content)),
        bool(re.search(r'<main id="tab_content"', content)),
    )
    return dict(zip(PAPER_PARTS, holds, strict=True))


def page_headings(content):
    """(hidden or not, text) of each `<h1>`: a page heads itself once."""
    return [
        (hooks_of(classes, "visually-hidden"), text)
        for classes, text in re.findall(
            r'<h1\b(?:[^>]*\sclass="([^"]*)")?[^>]*>(.*?)</h1>', content, re.S
        )
    ]


# an invalid field and what follows it, up to the next field, row or form's end
INVALID_FIELD = re.compile(
    r'<(?:input|select|textarea)\b[^>]*\sname="([\w-]+)"[^>]*aria-invalid="true"'
    r"[^>]*>((?:(?!<(?:input|select|textarea)\b|<tr\b|</form>).)*)",
    re.S,
)
FIELD_ERROR = re.compile(rf"<div {hook('invalid-feedback')}>([^<]*)</div>")


def field_errors(content):
    """(field name, message) of each error of each field a form marks invalid, in
    form order."""
    return [
        (name, message)
        for name, after in INVALID_FIELD.findall(content)
        for message in FIELD_ERROR.findall(after)
    ]


# each form control's tag, type (a select has none) and name
CONTROL = re.compile(
    r'<(input|select|textarea)\b(?:[^>]*?\btype="(\w+)")?[^>]*?\bname="(\w+)"'
)

# the text of a form's save-and-close button
SAVE_AND_CLOSE = re.compile(
    r'<button type="submit" id="_close"[^>]*>\s*([^<]*?)\s*</button>'
)


def field_value(content, name):
    """The value the rendered `<input>` named `name` holds, "" when it holds none."""
    field = re.search(rf'<input\b[^>]*\sname="{name}"[^>]*>', content)
    assert field, f"no <input> named {name}"
    found = re.search(r'\svalue="([^"]*)"', field[0])
    return found[1] if found else ""


def delete_question(content):
    """What each delete form's question, under its hidden line, names."""
    return re.findall(
        rf"<div {hook('modal-body')}>\s*{STALE_LINE}\s*<p>\s*Ar tikrai norite ištrinti: "
        r"<strong>([^<]*)</strong>\?",
        content,
    )


def form_posts_to(content, form_id):
    """The url the form `form_id` posts to, "" when no such form posts: its
    `hx-post` read after a space, so a `data-hx-post` never stands in for it."""
    found = re.search(
        rf'<form method="POST" id="{re.escape(form_id)}"[^>]* hx-post="([^"]*)"',
        content,
    )
    return found[1] if found else ""


# the name of each Tab the server marks open
OPEN_TAB = re.compile(r'<button\s+id="tab-(\w+)"[^>]*aria-selected="true"')


PAGING = re.compile(rf"<ul {hook('pagination')}[^>]*>(.*?)</ul>", re.S)
PAGE_LINK = re.compile(r'<a role="button"([^>]*)>(.*?)</a>', re.S)
PAGE_ARROWS = ("bi-chevron-double-left", "bi-chevron-double-right")


def page_links(content):
    """Each link the paging draws, in page order: its url, text, title, target,
    the arrow hooks on it and those on its icon. An arrow's text is ""."""
    return [
        _page_link(dict(ATTRIBUTE.findall(attrs)), inner)
        for paging in PAGING.findall(content)
        for attrs, inner in PAGE_LINK.findall(paging)
    ]


def _page_link(attributes, inner):
    icon = " ".join(re.findall(r'<i class="([^"]*)"', inner))
    return {
        "url": attributes.get("hx-get", ""),
        "text": re.sub(r"<[^>]*>", "", inner).strip(),
        "title": attributes.get("title", ""),
        "target": attributes.get("hx-target", ""),
        "hooks": hooks_of(attributes.get("class", ""), *PAGE_ARROWS),
        "icon": hooks_of(icon, *PAGE_ARROWS),
    }


def nav_tabs(content):
    """(name, url, label) of each tab the subnav offers."""
    return re.findall(
        r'<button\s+id="tab-(\w+)"[^>]*\shx-get="([^"]*)"[^>]*>'
        r"\s*([^<]*?)\s*</button>",
        content,
    )


def bar_parts(content):
    """How many of each part of the Quick-add bar a page draws, and how many `<div>`s
    are open where its first bar starts, from `.paper-skin` on."""
    counts = {
        name: len(re.findall(rf"<(?:div|button)\b[^>]*{hook(name)}", content))
        for name in ("quick-add", "year-rule", "quick-add__launch")
    }
    above = re.search(
        rf"<div {hook('paper-skin')}.*?(?=<div {hook('quick-add')})", content, re.S
    )
    before = above[0] if above else ""
    return counts | {
        "divs open": before.count("<div") - before.count("</div"),
    }


# a page's one bar, its `.paper-skin`'s own child
ONE_BAR = {
    "quick-add": 1,
    "year-rule": 1,
    "quick-add__launch": 1,
    "divs open": 1,
}


def quick_add_bar(content):
    """The Quick-add's bar, "" where a page draws none: the Launcher's list, which
    draws the page's pills again for a phone, comes after it."""
    found = re.search(
        element("div", "quick-add__bar") + r'.*?(?=<dialog id="launcher")',
        content,
        re.S,
    )
    return found[0] if found else ""


# an element's attributes and its text, of one that holds no other
PRESSED = re.compile(r"<(a|button)\b([^>]*)>\s*([^<]*?)\s*</\1>")


def phone_pair(content):
    """(whether it is the page's own quick pill, its form's url or "", label) of each
    pill a phone's bar keeps."""
    pairs = re.findall(
        element("div", "quick-add__pair") + r"[^>]*>(.*?)</div>",
        quick_add_bar(content),
        re.S,
    )
    return [
        (
            split_class(attrs, "quick-add__pill")[0] != (),
            dict(ATTRIBUTE.findall(attrs)).get("hx-get", ""),
            label,
        )
        for pair in pairs
        for _, attrs, label in PRESSED.findall(pair)
    ]


def named_groups(content, group, heading):
    """(whether its heading names it, the heading, what is drawn after it) of each group
    of links or buttons, by its class and its heading's."""
    return [
        (labelled_by == name_id, name, rest)
        for labelled_by, name_id, name, rest in re.findall(
            rf'<div role="group" aria-labelledby="([\w-]+)" {hook(group)}>\s*'
            rf'<p id="([\w-]+)" {hook(heading)}>([^<]*)</p>(.*?)</div>',
            content,
            re.S,
        )
    ]


def own_adds(content):
    """(whether its heading names it, the heading, its pills) of each group of the
    page's own adds the Launcher's list draws before its own groups, a pill (tag, the
    tab it waits for or "", whether a group lists it too, url, label)."""
    list_drawn = re.search(
        r'<dialog id="launcher"(.*?)' + element("div", "launcher__group"), content, re.S
    )
    return [
        (named, name, [_own_add(*pill) for pill in PRESSED.findall(pills)])
        for named, name, pills in named_groups(
            list_drawn[1] if list_drawn else "", "launcher__own", "launcher__heading"
        )
    ]


def _own_add(tag, attrs, label):
    named = dict(ATTRIBUTE.findall(attrs))
    tab = re.sub(r"^tab === '(\w+)'$", r"\1", named.get("x-show", ""))
    url = named.get("hx-get") or named.get("href", "")
    return tag, tab, bool(re.search(r"\sdata-listed\b", attrs)), url, label


def bar_controls(content):
    """(whether it is a menu, its other attributes) of what each controls slot of
    the Quick-add opens with, how many such menus the page draws, and the ids it draws
    twice."""
    slots = re.findall(
        rf"<div {hook('quick-add__controls')}>\s*<div([^>]*)>", quick_add_bar(content)
    )
    return (
        [split_class(attrs, "dropdown") for attrs in slots],
        len(re.findall(rf"<div {hook('dropdown')}>", content)),
        ids_drawn_twice(content),
    )


def popover_menus(content):
    """Each button's (menu it opens, name it goes by), then each menu's id."""
    return {
        "buttons": [
            (target, (label or text).strip())
            for target, label, text in re.findall(
                element("button", "dropdown__btn")
                + r'[^>]*\spopovertarget="([^"]+)"(?: aria-label="([^"]*)")?>([^<]*)<',
                content,
            )
        ],
        "menus": re.findall(
            element("div", "dropdown__menu") + r'[^>]*\sid="([^"]+)" popover>', content
        ),
    }


def ids_drawn_twice(content):
    ids = re.findall(r'\sid="([^"]*)"', content)
    return sorted({name for name in ids if ids.count(name) > 1})


def quick_add_pills(content):
    """(tag, the tab it waits for or "", its url attribute, label) of each pill of the
    Quick-add's bar."""
    return re.findall(
        r"<(a|button)(?:[^>]*x-show=\"tab === '(\w+)'\" x-cloak)?[^>]*"
        rf" {hook('quick-add__pill')} ((?:href|hx-get)=\"[^\"]*\")[^>]*>([^<]*)</\1>",
        quick_add_bar(content),
    )


FOLD_PART = re.compile(
    element("table", "main", "striped", "hover", "sticky-table")
    + r' class="[^"]*"(?P<attrs>[^>]*)>'
    r"(?P<body>.*?)</table>"
    rf"|<div {hook('alert')}>\s*(?P<notice>[^<]*?)\s*</div>"
    rf'|<div {hook("closed-fold")} x-data="\{{ shown: false \}}">(?P<head>.*?)'
    r"(?=<table)"
    rf"|(?P<filter_line><nav {hook('filter-line')}[^>]*>.*?</nav>)"
    r'|(?P<switch><button\b[^>]*role="switch".*?</button>)',
    re.DOTALL,
)
FOLDED = ' x-show="shown" x-cloak'
# (struck, title, closed label) of an owner's name cell: a closed one is struck
OWNER_NAME = re.compile(
    edit_row_opening()
    + r">\s*"
    + lead_link(
        "main__name",
        rf"(<s>)?([^<]*)(?:</s>)?(?: <span {hook('main__closed')}>([^<]*)</span>)?",
    )
    + r"\s*</td>"
)
FOLD_SWITCH = "the fold's switch"
OTHER_FILTER_LINE = "another filter line"
OTHER_SWITCH = "another switch"
# a Switch's <button> attributes and its label
SWITCH = re.compile(
    r"<button\b([^>]*)>\s*"
    rf'<span {hook("switch__track")} aria-hidden="true">'
    rf"<span {hook('switch__knob')}></span></span>\s*"
    rf"<span {hook('switch__label')}>([^<]*)</span>\s*</button>"
)
ATTRIBUTE = re.compile(r'([:@\w.-]+)="([^"]*)"')
# the input {% csrf_token %} draws, before its value
CSRF = 'type="hidden" name="csrfmiddlewaretoken"'
# the user menu's Log out, as its msgstr spells it
LOG_OUT = "Išsiregistruoti"
# Django's translated refusal of an empty required field
REQUIRED = "Šis laukas yra privalomas."
ENTER_THE_PRICE = "Įveskite kainą."
PRICE_NOT_ADDED = "Kaina nepridėta: paspauskite „Pridėti“."
# Django's translated placeholder of an unpicked select
PICK = "- Pasirinkti -"
# Django's translated refusal of a choice the field does not offer
INVALID_CHOICE = "Pasirinkite tinkamą reikšmę. Parinkta reikšmė nėra galima."
# core/validators.py's refusals of a title, as the Lithuanian locale words them
NO_LATIN_LETTER_OR_DIGIT = (
    "Pavadinime turi būti bent viena lotyniška raidė arba skaitmuo."
)
TITLE_CHARACTERS = (
    "Pavadinimas gali turėti tik raides, skaičius, tarpus, brūkšnelius ir "
    "pabraukimo simbolius."
)
EXPANDS = "Pavadinime negali būti „½“."
# a saving's or pension's refusal of an empty Amount beside an empty Fee
NO_AMOUNT = "Laukeliai `Suma` ir `Mokestis` abu negali būti tušti."
# a money field's refusal of an amount past core's MONEY_MAX
MONEY_TOO_LARGE = "Suma negali būti didesnė nei 10.000.000."
NOT_A_NUMBER = "Įveskite skaičių."
TWO_DECIMALS = "Daugiausia du skaitmenys po kablelio."
# the receipt import's refusals of what its lines add up to
RECEIPT_TOO_LARGE = "Čekio suma negali būti didesnė nei 10.000.000."
RECEIPT_TOO_MANY = "Čekio kiekis negali būti didesnis nei 2.147.483.647."


def account_closed(title: str, year: int) -> str:
    """A dated form's refusal of the account `title`, closed in `year`."""
    return (
        "Data negali būti vėlesnė nei sąskaitos uždarymo data. "
        f"Sąskaita „{title}“ buvo uždaryta {year}."
    )


# a dated form's refusal of a fund closed in 1999
FUND_CLOSED = "Fondas uždarytas 1999."


def switch_attributes(model):
    """A Switch's <button> attributes when it presses the Alpine variable `model`."""
    return {
        "type": "button",
        "role": "switch",
        "class": ("switch",),
        ":aria-checked": f"{model} ? 'true' : 'false'",
        "@click": f"{model} = ! {model}",
    }


def switches(content):
    """(attributes, label) of each Switch in `content`."""
    return [
        (_hooked_class(dict(ATTRIBUTE.findall(attrs)), "switch"), label)
        for attrs, label in SWITCH.findall(content)
    ]


def _hooked_class(attributes, *meant):
    """`attributes`, its class read as the hooks of `meant` it carries."""
    return {**attributes, "class": hooks_of(attributes.get("class", ""), *meant)}


def _is_fold_switch(head, label):
    """Whether the fold's head is its switch alone, labelled `label`."""
    if not SWITCH.fullmatch(head.strip()):
        return False
    return switches(head) == [(switch_attributes("shown"), label)]


def _owner_table(part):
    """(attributes, header cells, (title, struck, closed label) of each owner) of a
    fold's table."""
    owners = OWNER_NAME.findall(part["body"])
    return (
        part["attrs"],
        head_cells(part["body"]),
        [(title, bool(struck), closed) for struck, title, closed in owners],
    )


def closed_fold(content, label):
    """The tab's tables, notice, the fold's head, and any filter line or switch
    outside it, in page order; `label` is the switch that unfolds the closed owners,
    and a head holding anything else reads as its markup."""
    readers = {
        "notice": lambda part: part["notice"],
        "head": lambda part: (
            FOLD_SWITCH if _is_fold_switch(part["head"], label) else part["head"]
        ),
        "filter_line": lambda part: OTHER_FILTER_LINE,
        "switch": lambda part: OTHER_SWITCH,
    }
    return [
        next(
            (read for name, read in readers.items() if part[name] is not None),
            _owner_table,
        )(part)
        for part in FOLD_PART.finditer(content)
    ]


# an empty Card's figure is its bare dash; stop at the next label, never pair Cards
IN_CARD = r"(?:(?!trend-card__label).)*?"

CARD_LABEL = rf"<div {hook('trend-card__label')}>([^<]*)</div>"
CARD_TO_FIGURE = (
    rf"{CARD_LABEL}{IN_CARD}"
    rf"(?:<span {hook('trend-card__figure')}[^>]*>"
    rf"|<div {hook('trend-card__value--empty')}>)"
    r"([^<]*)"
)
CARD_FIGURE = re.compile(CARD_TO_FIGURE, re.S)
CARD_TO_NOTE = CARD_TO_FIGURE + rf"{IN_CARD}<div {hook('trend-card__note')}>([^<]*)"
PANEL_HEAD = re.compile(
    rf"<h2 {hook('panel__title')}>([^<]*)</h2>"
    rf"(?:\s*<p {hook('panel__subtitle')}>([^<]*)</p>)?"
)
CARD = re.compile(CARD_TO_NOTE + r"</div>", re.S)
# a zero delta draws no sign at all, so `data-sign=""` matches nothing
DELTA_CARD = re.compile(
    CARD_TO_NOTE + r'<br><span(?: data-sign="([^"]+)")?>([^<]*)</span></div>', re.S
)
TOOLTIP = re.compile(
    rf'<span {hook("trend-card__explanation")} role="tooltip"><p>([^<]*)'
)
EDIT_BUTTON = re.compile(
    rf'<button type="button" {hook("trend-card__edit")} hx-get="([^"]*)"'
    rf'[^>]*hx-target="#mainModal"[^>]*><i {hook("bi-pencil")}'
)
CARD_VALUE = re.compile(
    rf"{CARD_LABEL}\s*(<div {hook('trend-card__value')}>.*?</div>)",
    re.S,
)


def stat_cards(content):
    """(label, figure, note) of each Card with no delta (`delta_stat_cards` reads those)."""
    return CARD.findall(content)


def panel_heads(content):
    """(title, subtitle) of each Panel; "" for a Panel with no subtitle."""
    return PANEL_HEAD.findall(content)


def select_year(user, year):
    user.year = year
    user.save()


def stat_card_figures(content):
    """Each Card's figure by its label, a Card with no note too."""
    return dict(CARD_FIGURE.findall(content))


def delta_stat_cards(content):
    """(label, figure, note, sign, delta) of each Card with a delta."""
    return DELTA_CARD.findall(content)


def stat_card_edit_urls(content):
    """The url each Card's pencil opens in the modal."""
    return EDIT_BUTTON.findall(content)


def stat_card_values(content):
    """Each Card's value element (arrow, figure, meta stack), by its label."""
    return dict(CARD_VALUE.findall(content))


def stat_card_tooltips(content):
    return TOOLTIP.findall(content)


def render_cotton(source, **context):
    # only the cotton loader rewrites <c-...>, so a string runs its compiler by hand
    processed = CottonCompiler().process(source)
    return engines["django"].from_string(processed).render(context)


def count_queries(run, starting_with="", containing=""):
    with CaptureQueriesContext(connection) as queries:
        run()
    return sum(
        query["sql"].startswith(starting_with) and containing in query["sql"]
        for query in queries
    )


def setup_view(view, request, *args, **kwargs):
    """`as_view()` without dispatch: the view instance, to test its methods."""
    view.request = request
    view.args = args
    view.kwargs = kwargs
    return view


def with_session(request):
    """Gives a `RequestFactory` request the empty session the middleware would."""
    SessionMiddleware(lambda request: None).process_request(request)
    return request


def view_for(rf, user, view_class, path="/", **kwargs):
    request = with_session(rf.get(path))
    request.user = user
    return setup_view(view_class(), request, **kwargs)


def quantity_at_most(limit, lang="lt"):
    """A quantity field's refusal of an amount over `limit`."""
    return {
        "lt": f"Kiekis negali būti didesnis nei {limit}.",
        "en": f"The quantity cannot be more than {limit}.",
    }[lang]


def at_least(limit):
    """Django's `MinValueValidator` message, as the Lithuanian locale words it."""
    return f"Įsitikinkite, kad reikšmė yra didesnė arba lygi {limit}."


def at_most(limit):
    """Django's `MaxValueValidator` message, as the Lithuanian locale words it."""
    return f"Įsitikinkite, kad reikšmė yra mažesnė arba lygi {limit}."


def slug_taken(title):
    """core/validators.py's refusal of a title whose slug `title` holds."""
    return f"Pavadinimas per daug panašus į jau esantį „{title}“."


def not_a_choice(value):
    """Django's refusal of a value a model field's choices lack, as the Lithuanian
    locale words it."""
    return f"Nurodykite tinkamą reikšmę. {value} nėra galimas pasirinkimas."


def too_short(limit, length):
    """Django's `MinLengthValidator` message for a value of `length` characters, as
    the Lithuanian locale words it."""
    return (
        f"Įsitikinkite, kad reikšmė sudaryta iš nemažiau kaip {limit} ženklų "
        f"(dabartinis ilgis {length})."
    )


# the refusal of a value shorter than 3 characters, its length formatted in
TOO_SHORT_OF_3 = too_short(3, "{}")


def too_long(limit, length):
    """Django's `MaxLengthValidator` message for a value of `length` characters, as
    the Lithuanian locale words it."""
    return (
        f"Įsitikinkite, kad reikšmė sudaryta iš nedaugiau kaip {limit} ženklų "
        f"(dabartinis ilgis {length})."
    )


# a per-day figure is cents over a month's days, so it can hold a fraction of a cent
DAY_FIGURE_CENTS = st.builds(
    truediv, st.integers(min_value=-(10**8), max_value=10**8), st.integers(1, 31)
)


def drawn_euros(figure):
    """A drawn money figure ("1.234,5", "+17", "planas -588") read back in euros."""
    return Decimal(figure.split()[-1].replace(".", "").replace(",", "."))


def assert_slug_unique_per_journal(model, first, second, journal):
    """A second title slugging to the first one's slug in one journal is refused.

    SQLite names the constraint's columns, not the constraint (permitted-deviations.md).
    """
    model.objects.create(title=first, journal=journal)

    table = re.escape(model._meta.db_table)
    with pytest.raises(
        IntegrityError,
        match=rf"^UNIQUE constraint failed: {table}\.journal_id, {table}\.slug$",
    ):
        model.objects.create(title=second, journal=journal)


def refused_form():
    """The answer to a login form sent without its CSRF token."""
    return Client(enforce_csrf_checks=True).post(reverse("users:login"))
