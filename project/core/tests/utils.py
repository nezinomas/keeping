import re

from django.db import connection
from django.template import engines
from django.test.utils import CaptureQueriesContext
from django_cotton.compiler_regex import CottonCompiler

PICKER_SCRIPT = r'<script[^>]*src="[^"]*/js/([a-z]+-picker\.js)"'
STICKY_HEADERS = r'<script nonce="[^"]*" src="/static/js/sticky-table-headers.js">'


def edit_row_opening(url):
    """The start tag of a list row whose double-click opens `url` in the modal."""
    return f'<tr hx-get="{url}" hx-trigger="dblclick" hx-target="#mainModal"'


ANY_URL = r'([^"]*)'


def row_start(url=r'[^"]*'):
    """`edit_row_opening` as a pattern, `url` a regex (its fixed text holds none):
    pass `ANY_URL` to capture the url."""
    return edit_row_opening(url)


ROW = re.compile(row_start(ANY_URL) + r"[^>]*>(.*?)</tr>", re.DOTALL)
# (class, text) of each header cell
HEAD_CELL = re.compile(r'<th(?: class="([^"]*)")?>([^<]*)</th>')
ROW_BUTTON = re.compile(
    r'<td class="(edit-col|delete-col)">\s*<a role="button" hx-get="([^"]*)"'
)


def row_forms(content):
    """(the url a double click opens, [(column, url) of each button]) of each row."""
    return [(url, ROW_BUTTON.findall(cells)) for url, cells in ROW.findall(content)]


def clean_content(rendered):
    return str(rendered).replace("\n", "").replace("\t", "").replace("  ", "")


def tab_fragment(client, url):
    """A tab's fragment, as htmx asks for it."""
    return client.get(url, headers={"HX-Request": "true"}).content.decode()


PAPER_PARTS = ("bundle", "subnav", "quick-add", "sticky headers", "tab panel")


def paper_page_parts(content):
    """Whether `content` holds each part only a whole paper page draws."""
    holds = (
        '<link rel="stylesheet" href="/static/css/paper.min.css">' in content,
        bool(re.search(rf"<nav {hook('subnav')}>", content)),
        bool(re.search(rf"<div {hook('quick-add')}", content)),
        bool(re.search(STICKY_HEADERS, content)),
        'id="tab_content"' in content,
    )
    return dict(zip(PAPER_PARTS, holds, strict=True))


def form_posts_to(content, form_id, url):
    form = rf'<form method="POST" id="{form_id}"[^>]* hx-post="{re.escape(url)}"'
    return bool(re.search(form, content))


def nav_tabs(content):
    """(name, url) of each tab the subnav offers."""
    return re.findall(r'<button\s+id="tab-(\w+)"[^>]*hx-get="([^"]*)"', content)


def pills_a_phone_hides(content):
    """(tag, label) of each quick-add pill marked for a phone to hide."""
    return re.findall(
        rf"<(a|button)[^>]* data-phone=\"hidden\" {hook('quick-add__pill')}[^>]*>"
        r"([^<]*)</\1>",
        content,
    )


def quick_add_pills(content):
    """(tag, the tab it waits for or "", its url attribute, label) of each pill."""
    return re.findall(
        r"<(a|button)(?:[^>]*x-show=\"tab === '(\w+)'\" x-cloak)?[^>]*"
        rf" {hook('quick-add__pill')} ((?:href|hx-get)=\"[^\"]*\")[^>]*>([^<]*)</\1>",
        content,
    )


FOLD_PART = re.compile(
    r'<table class="main striped hover sticky-table"(?P<attrs>[^>]*)>'
    r"(?P<body>.*?)</table>"
    r'|<div class="alert">\s*(?P<notice>[^<]*?)\s*</div>'
    r'|<div class="closed-fold" x-data="\{ shown: false \}">(?P<head>.*?)(?=<table)'
    r'|(?P<filter_line><nav class="filter-line"[^>]*>.*?</nav>)'
    r'|(?P<switch><button\b[^>]*role="switch".*?</button>)',
    re.DOTALL,
)
FOLDED = ' x-show="shown" x-cloak'
FOLD_SWITCH = "the fold's switch"
OTHER_FILTER_LINE = "another filter line"
OTHER_SWITCH = "another switch"
# a Switch's <button> attributes and its label
SWITCH = re.compile(
    r"<button\b([^>]*)>\s*"
    r'<span class="switch__track" aria-hidden="true">'
    r'<span class="switch__knob"></span></span>\s*'
    r'<span class="switch__label">([^<]*)</span>\s*</button>'
)
ATTRIBUTE = re.compile(r'([:@\w-]+)="([^"]*)"')


def switch_attributes(model):
    """A Switch's <button> attributes when it presses the Alpine variable `model`."""
    return {
        "type": "button",
        "role": "switch",
        "class": "switch",
        ":aria-checked": f"{model} ? 'true' : 'false'",
        "@click": f"{model} = ! {model}",
    }


def switches(content):
    """(attributes, label) of each Switch in `content`."""
    return [
        (dict(ATTRIBUTE.findall(attrs)), label)
        for attrs, label in SWITCH.findall(content)
    ]


def _is_fold_switch(head, label):
    """Whether the fold's head is its switch alone, labelled `label`."""
    if not SWITCH.fullmatch(head.strip()):
        return False
    return switches(head) == [(switch_attributes("shown"), label)]


def closed_fold(content, label):
    """The tab's tables, notice, the fold's head, and any filter line or switch
    outside it, in page order; `label` is the switch that unfolds the closed owners,
    and a head holding anything else reads as its markup."""
    parts = []
    for part in FOLD_PART.finditer(content):
        if part["notice"] is not None:
            parts.append(part["notice"])
        elif part["head"] is not None:
            parts.append(
                FOLD_SWITCH if _is_fold_switch(part["head"], label) else part["head"]
            )
        elif part["filter_line"] is not None:
            parts.append(OTHER_FILTER_LINE)
        elif part["switch"] is not None:
            parts.append(OTHER_SWITCH)
        else:
            parts.append(
                (
                    part["attrs"],
                    HEAD_CELL.findall(part["body"]),
                    re.findall(
                        row_start() + r">\s*"
                        r'<td class="text-left main__name">(.*?)</td>',
                        part["body"],
                    ),
                )
            )
    return parts


# an empty Card's figure is its bare dash; stop at the next label, never pair Cards
IN_CARD = r"(?:(?!trend-card__label).)*?"


def hook(name):
    """A class attribute holding `name` as one of its classes, in any order."""
    return rf'class="(?:[^"]*\s)?{name}(?:\s[^"]*)?"'


CARD_TO_NOTE = (
    rf"<div {hook('trend-card__label')}>([^<]*)</div>{IN_CARD}"
    rf"(?:<span {hook('trend-card__figure')}[^>]*>"
    rf"|<div {hook('trend-card__value--empty')}>)"
    rf"([^<]*){IN_CARD}"
    rf"<div {hook('trend-card__note')}>([^<]*)"
)
CARD = re.compile(CARD_TO_NOTE + r"(?:<br><span[^>]*>[^<]*</span>)?</div>", re.S)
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
    rf"<div {hook('trend-card__label')}>([^<]*)</div>\s*"
    rf"(<div {hook('trend-card__value')}>.*?</div>)",
    re.S,
)


def stat_cards(content):
    """(label, figure, note) of each Card."""
    return CARD.findall(content)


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


def view_for(rf, user, view_class, path="/", **kwargs):
    request = rf.get(path)
    request.user = user
    return setup_view(view_class(), request, **kwargs)
