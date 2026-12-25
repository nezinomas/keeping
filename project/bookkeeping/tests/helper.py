import json
import re
from contextlib import contextmanager
from datetime import date
from html import unescape
from html.parser import HTMLParser
from unittest.mock import DEFAULT, patch

from django.urls import reverse
from django_htmx.middleware import HtmxDetails

from ...accounts.models import AccountBalance
from ...accounts.tests.factories import AccountBalanceFactory, AccountFactory
from ...core.tests.utils import (
    TAB_CONTENT_SYNC,
    count_queries,
    element,
    flat_figure_cells,
    hook,
    hooks_of,
    split_class,
    stat_cards,
    tab_fragment,
    view_for,
)
from ...savings.models import SavingType
from ...savings.tests.factories import SavingTypeFactory
from ...transactions.tests.factories import SavingChangeFactory
from .. import balance_sources, views
from .signals.helpers import buy, sell, worth

# the Fondai tab's two tables and the kind of fund each lists
KINDS = (("savings", "funds"), ("pensions", "pensions"))

WORTH_VIEWS = (views.AccountsWorthNew, views.SavingsWorthNew, views.PensionsWorthNew)


def seed_account_balances(rows):
    """(account title, year, {field: value}) rows, as the only balances."""
    accounts = [AccountFactory(title=title) for title, *_ in rows]
    # each account's save re-syncs the journal; the seeded rows replace what it wrote
    AccountBalance.objects.all().delete()
    for account, (_, year, values) in zip(accounts, rows):
        AccountBalanceFactory(account=account, year=year, **values)


def worth_form(form_class, user, *, today, now, **kwargs):
    owners = {view.form_class: view.owner_service_class for view in WORTH_VIEWS}
    return form_class(
        user=user,
        today=today,
        now=now,
        owners=owners[form_class](user).items(),
        **kwargs,
    )


def post_data(rows):
    data = {"form-TOTAL_FORMS": len(rows), "form-INITIAL_FORMS": 0}
    for number, row in enumerate(rows):
        data |= {f"form-{number}-{name}": value for name, value in row.items()}
    return data


def fund_with_a_sell(title, bought, sold, *, fee=0, kind="funds"):
    """Bought in 1999, sold in part or whole that June, worth 0 at the year end."""
    return _sold(SavingTypeFactory(title=title, type=kind), bought, sold, fee)


def closed_fund_with_a_sell(title, bought, sold, closed, *, fee=0, kind="funds"):
    """`fund_with_a_sell`, the fund closed in `closed`."""
    fund = SavingTypeFactory(title=title, type=kind, closed=closed)
    return _sold(fund, bought, sold, fee)


def _sold(fund, bought, sold, fee):
    buy(fund, bought, fee=fee)
    sell(fund, sold)
    worth(fund, 0)
    return fund


def stale_fund(title="Stale", kind="funds"):
    """Worth 1 000,00 on 1 March, then 400,00 of it sold in June: the worth is stale."""
    fund = SavingTypeFactory(title=title, type=kind)
    buy(fund, 100000)
    worth(fund, 100000, month=3, day=1)
    sell(fund, 40000)
    return fund


# the classes of a table cell the skin reads
CELL_HOOKS = (
    "funds-table__labels",
    "funds-table__name",
    "main__date",
    "main__figure",
    "main__group-start",
    "main__total",
)


def cell(*hooks, rest=""):
    """A cell's attributes as cell_attrs reads them: its hooks, then the rest."""
    return tuple(sorted(hooks)), rest


def cell_attrs(attrs):
    """A cell's attributes, its class read as the CELL_HOOKS it carries."""
    return split_class(attrs, *CELL_HOOKS)


def row_tags(content, title):
    """(cell_attrs, text) of each `<td>` in the row titled `title`."""
    row = re.search(rf"<tr>\s*<td[^>]*>{title}</td>(.*?)</tr>", content, re.S)
    assert row, f"no row titled {title}"
    return [
        (cell_attrs(attrs), text.strip())
        for attrs, text in re.findall(r"<td([^>]*)>(.*?)</td>", row.group(1), re.S)
    ]


def row_cells(content, title):
    return [text for _attrs, text in row_tags(content, title)]


# a Card's value and its state, the modifier beside the value's class
CARD_STATE = re.compile(
    element(r"\w+", "trend-card__value")
    + r'[^>]*\sclass="(?:[^"]*\s)?trend-card__value--(\w+)(?:\s[^"]*)?"'
)
CARD_UNIT = re.compile(rf"<span {hook('trend-card__unit')}>([^<]*)</span>")


def inside_div(content, hook_name):
    """What the first `<div>` carrying `hook_name` holds, up to its own `</div>`."""
    opening = re.search(rf"<div\b[^>]*{hook(hook_name)}[^>]*>", content)
    assert opening, f"no <div> hooked {hook_name}"

    depth = 1
    for tag in re.finditer(r"<(/?)div\b", content[opening.end() :]):
        depth += -1 if tag[1] else 1
        if not depth:
            return content[opening.end() : opening.end() + tag.start()]
    raise AssertionError(f"the <div> hooked {hook_name} never closes")


def tab_cards(content):
    """(label, figure with its unit, note, state) of each Card with no delta in
    the Cards row that opens the tab, read inside the row's own element."""
    row = inside_div(content, "stat-cards")
    return [
        (
            label,
            figure + "".join(CARD_UNIT.findall(card)),
            note,
            CARD_STATE.search(card).group(1),
        )
        for card in re.split(rf"<div {hook('trend-card')}>", row)[1:]
        for label, figure, note in stat_cards(card)
    ]


def cell_texts(table):
    """Each row's cells as text, tags and spacing gone: head, body and foot."""
    return [
        [words(cell) for cell in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", row, re.S)]
        for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table, re.S)
    ]


def script_json(content, script_id):
    found = re.search(rf'<script id="{script_id}"[^>]*>(.*?)</script>', content, re.S)
    assert found, f"no <script id={script_id}>"
    return json.loads(found.group(1))


def switch_a_into_b(
    *, kind="funds", checked=date(1999, 3, 1), on=date(1999, 6, 1), a_zeroed=False
):
    """A bought for 1 000,00 in 1999, worth 1 300,00 on `checked`, switched whole to B
    on `on`; B worth 1 400,00 at the end of that year, and A 0 at 1999's when
    `a_zeroed`."""
    a = SavingTypeFactory(title="A", type=kind)
    b = SavingTypeFactory(title="B", type=kind)
    buy(a, 100000)
    worth(a, 130000, month=checked.month, day=checked.day, year=checked.year)
    SavingChangeFactory(from_account=a, to_account=b, price=130000, fee=0, date=on)
    if a_zeroed:
        worth(a, 0)
    worth(b, 140000, year=on.year)
    return a, b


# a cell's class holding a figure's hook, whatever class sits beside it (Q194):
# `<td{FIGURE}`
FIGURE = f" {hook('main__figure')}"
# a figure that starts a column group (sass.md *Tables*, *Column groups*)
GROUP_FIGURE = (
    rf"(?=[^>]*\s{hook('main__figure')})(?=[^>]*\s{hook('main__group-start')})"
    r' class="[^"]*"'
)
# a Panel's title, beside the control it may hold, and a table's class inside its
# scroll box
PANEL_TITLE = (
    rf"<h2 {hook('panel__title')}>([^<]*?)\s*"
    rf"(?:<span {hook('panel__control')}>[\s\S]*?</button>\s*</span>\s*)?</h2>\s*"
)
# a `<c-notice>`'s text
NOTICE = re.compile(rf"<div {hook('alert')}>\s*([^<]*?)\s*</div>")
BOXED_TABLE = rf'<div {hook("table-responsive")}>\s*<table class="([^"]*)"'


def panel_of(content, panel_id):
    """(the start tag's attributes, the inside) of the Panel `panel_id`."""
    found = re.search(
        rf'<section\b(?=[^>]*(?<![\w-])id="{panel_id}")([^>]*)>(.*?)</section>',
        content,
        re.S,
    )
    assert found, f"no Panel with id {panel_id}"
    return found.groups()


def panel_table(content, panel_id):
    """The table inside the Panel `panel_id`: a tab draws several tables."""
    tables = re.findall(r"<table\b.*?</table>", panel_of(content, panel_id)[1], re.S)
    assert len(tables) == 1, f"{len(tables)} tables in the Panel {panel_id}"
    return tables[0]


def tab_table(client, url_name, panel_id):
    """The table in the Panel `panel_id` on the tab at `url_name`, as its reload draws
    it, its figure cells flat."""
    return panel_table(
        flat_figure_cells(tab_fragment(client, reverse(url_name))), panel_id
    )


# the Summary's Tab row, up to its end: the Span sits in it, after the Tabs
SUMMARY_SUBNAV = re.compile(r'<div id="summary-subnav"[^>]*>.*?</nav>', re.S)
SPAN_ITEM = re.compile(
    rf'<button id="span-[0-9]" type="button" {hook("span-item")}( aria-current="true")?'
    r' hx-get="([^"]+)" hx-push-url="true" hx-target="#tab_content">([^<]+)</button>'
)


def span_items(markup):
    """Each Span item in `markup`: its label, its url, whether it is the open one."""
    return [
        (label, unescape(url), bool(current))
        for current, url, label in SPAN_ITEM.findall(markup)
    ]


def span_line(content):
    """Each Span item in the Tab row."""
    return span_items("".join(SUMMARY_SUBNAV.findall(content)))


def words(markup):
    """`markup`'s text, tags and spacing gone."""
    return " ".join(re.sub(r"<[^>]+>", " ", markup).split())


QUIET = ("check-line--quiet",)
# Apžvalga's Check line when its figures match
MATCHES = "✓ Sutampa su metų pinigų srautu."
# Fondai's Check line: when to press its refresh
FUNDS_SENTENCE = (
    "Likučiai atnaujinami patys, kai išsaugote įrašą. "
    "Spauskite, jei skaičiai atrodo neteisingi."
)

REFRESH_URL = reverse("bookkeeping:regenerate_balances")

# a failed refresh's sentence, in its Check line
FAILED_REFRESH = (
    "Likučių perskaičiuoti nepavyko, niekas nepakeista. Bandykite dar kartą."
)
# a Check line: its class, its sentence, then its refresh button
CHECK_LINE = re.compile(
    element("p", "check-line")
    + r' class="([^"]*)"[^>]*>\s*'
    + rf"<span {hook('check-line__text')}>(.*?)</span>\s*"
    + r'<button type="button" id="([^"]*)" '
    + rf'{hook("ink-act")} hx-post="([^"]*)"[^>]*>(.*?)</button>',
    re.S,
)


def check_lines(content):
    """(look, sentence, button id, button url, button text) of each Check line in
    `content`, tags and spacing gone."""
    return [
        (
            hooks_of(classes, "check-line--quiet", "check-line--mismatch"),
            words(sentence),
            button_id,
            url,
            words(label),
        )
        for classes, sentence, button_id, url, label in CHECK_LINE.findall(content)
    ]


# a Check line's id, then its button's swap: target, swap and indicator
CHECK_LINE_SWAP = re.compile(
    element("p", "check-line")
    + r'[^>]*\sid="([^"]*)"[^>]*>(?:(?!</p>).)*?<button\b[^>]*\shx-target="([^"]*)"'
    + r'[^>]*\shx-swap="([^"]*)"[^>]*\shx-indicator="([^"]*)"',
    re.S,
)


def check_line_swaps(content):
    """(line id, its button's hx-target, hx-swap, hx-indicator) of each Check line."""
    return CHECK_LINE_SWAP.findall(content)


def check_line_places(content):
    """Each Check line's place: (the id of the Panel holding it, "" outside any; the
    ids of the Panels closed before it)."""
    return [
        _panel_around(content[: line.start()]) for line in CHECK_LINE.finditer(content)
    ]


def _panel_around(before):
    """(the Panel still open at the end of `before`, "" when none, or one with no id;
    the Panels closed in it): Panels never nest."""
    opened = re.findall(r'<section\b(?:[^>]*\bid="([^"]*)")?', before)
    closed = before.count("</section>")
    return (opened[closed] if len(opened) > closed else "", opened[:closed])


PANELS = re.compile(PANEL_TITLE + r"(.*?)</section>", re.S)


def panels_titled(content, title):
    """What each Panel titled `title` holds."""
    return [body for drawn, body in PANELS.findall(content) if drawn == title]


def rendered_on(rf, user, view_class, today):
    """The view's page with its `today` set apart from the real clock, so a view
    reading the clock shows."""
    view = view_for(rf, user, view_class)
    view.request.htmx = HtmxDetails(view.request)
    view.today = today
    return view.get(view.request).content.decode()


def row_titles(table):
    return re.findall(r"<tr>\s*<td[^>]*>([^<]*)</td>", table)


FUNDS_TAB = "bookkeeping:tab_funds"


def funds_table(client, panel_id="savings"):
    """The Fondai tab's table in the Panel `panel_id`: savings or pensions."""
    return tab_table(client, FUNDS_TAB, panel_id)


def signed_cells(cells):
    """(text, its data-sign or "") of each of the (cell_attrs, text) `cells`."""
    return [
        (text, (re.findall(r'data-sign="(\w+)"', rest) or [""])[0])
        for (_hooks, rest), text in cells
    ]


def total_tags(table):
    """(cell_attrs, text) of each cell of `table`'s foot rows."""
    foot = re.search(r"<tfoot>(.*?)</tfoot>", table, re.S)
    assert foot, "no <tfoot> in the table"
    return [
        (cell_attrs(attrs), text.strip())
        for attrs, text in re.findall(
            r"<t[hd]([^>]*)>(.*?)</t[hd]>", foot.group(1), re.S
        )
    ]


def total_cells(table):
    """The cells of `table`'s foot rows, one string each."""
    return [text for _attrs, text in total_tags(table)]


def _syncs() -> dict:
    """Each balance sync, by its name in `balance_sources`."""
    return {
        "sync_accounts": balance_sources.sync_accounts,
        "sync_savings": balance_sources.sync_savings,
        "sync_pensions": balance_sources.sync_pensions,
    }


@contextmanager
def quiet_syncs():
    """Saves inside the block sync no balance; yields each sync's stand-in by name."""
    with patch.multiple(balance_sources, **dict.fromkeys(_syncs(), DEFAULT)) as stubs:
        yield stubs


@contextmanager
def quiet_build(user):
    """Builds rows without the per-save balance syncs, then runs, once each, only the
    syncs a save inside the block called, as a per-save build would.

    Build balance rows after the block: a closing sync overwrites its kind's rows built
    inside.
    """
    syncs = _syncs()
    with quiet_syncs() as stubs:
        yield
    for name, sync in syncs.items():
        if stubs[name].called:
            sync(user)


def view_queries(client, user, name, build, count):
    """Queries the view runs once `build(i)` has made `count` saving types."""
    with quiet_build(user):
        while SavingType.objects.count() < count:
            build(SavingType.objects.count())
    return count_queries(lambda: client.get(reverse(name)))


TAB_CONTENT = "#tab_content"
# the `hx-sync` value core's `TAB_CONTENT_SYNC` hands down: its queue and strategy
TAB_CONTENT_SYNC_VALUE = re.search(r'"([^"]*)"', TAB_CONTENT_SYNC)[1]
# an element htmx reads no end tag for
VOID = {"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source"}


class _TabContentRequests(HTMLParser):
    """(name, method, synced) of each GET into `#tab_content` and of each write, in
    page order: named by its id, or by its tag and url, a reload listener by its id
    and url; synced when its own `hx-sync`, or else the nearest `hx-sync:inherited`
    around it, names the Tab content's queue."""

    def __init__(self):
        super().__init__()
        # (tag, the queue it hands down, the target it hands down) of each open element
        self.open = []
        self.requests = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        handed_queue, handed_target = self.open[-1][1:] if self.open else ("", "")
        queue = values.get("hx-sync:inherited", handed_queue)
        target = values.get("hx-target:inherited", handed_target)
        synced = values.get("hx-sync", queue) == TAB_CONTENT_SYNC_VALUE
        for method in ("get", "post", "put", "patch", "delete"):
            attribute = f"hx-{method}"
            if attribute not in values or (
                method == "get" and values.get("hx-target", target) != TAB_CONTENT
            ):
                continue
            name = values.get("id") or f"{tag} {values[attribute]}"
            if "from:body" in values.get("hx-trigger", ""):
                name = f"{name} {values[attribute]}"
            self.requests.append((name, method, synced))
        if tag not in VOID:
            self.open.append((tag, queue, target))

    def handle_endtag(self, tag):
        tags = [open_tag for open_tag, *_ in self.open]
        if tag in tags:
            del self.open[len(tags) - 1 - tags[::-1].index(tag) :]


def tab_content_requests(content):
    """(name, method, synced) of each GET into `#tab_content` and each write."""
    parser = _TabContentRequests()
    parser.feed(content)
    return parser.requests


def tab_reload(url):
    """The Tabs' reload of `url`, as `tab_content_requests` reads it: synced."""
    return (f"tab-reload {url}", "get", True)
