import json
import re
from datetime import date, datetime
from functools import partial

import pytest
import time_machine
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from ...core.tests.utils import (
    ATTRIBUTE,
    BIN_HEAD,
    MONTH_NAMES,
    NOT_FOUND,
    ONE_BAR,
    ONE_BUNDLE,
    OPTIONS,
    PAGE_TITLE,
    PICK,
    acts_both_ways,
    bar_controls,
    bar_parts,
    both_ways,
    bundles,
    chart_data,
    count_queries,
    delete_question,
    element,
    field_errors,
    field_value,
    form_posts_to,
    head_cells,
    hook,
    hooks_of,
    lead_text,
    nav_tabs,
    page_headings,
    panel_heads,
    paper_page_parts,
    popover_menus,
    quantity_at_most,
    quick_add_bar,
    select_year,
    stat_cards,
)
from ..models import Count, CountType
from ..tabs import TABS
from .factories import CountFactory, CountTypeFactory
from .urls import counter_url

pytestmark = pytest.mark.django_db

# a count row's date, the text of its Lead cell's link, then its quantity
COUNT_ROW = re.compile(
    lead_text("main__date") + rf"\s*<td {hook('main__figure')}>([^<]*)</td>"
)
SAVED = {"date": "1999-01-01", "quantity": 68}
HEAT_LEVELS = ("l0", "l1", "l2", "l3", "l4")
# the counter the tests seed their counts under
TITLE = "Kava"
# (type, name, value) of each input a form draws
INPUT = re.compile(r'<input type="([^"]*)" name="([^"]*)"(?: value="([^"]*)")?')
ALERT = re.compile(rf"<div {hook('alert')}>\s*([^<]*?)\s*</div>")
CHART = re.compile(r'<div id="chart-([a-z-]+)-container">')
TAB_NAMES = ["index", "periodicity", "history", "data"]
DAYS_IN_1999 = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def _count(**kwargs):
    return CountFactory(count_type__title=TITLE, **kwargs)


def _inputs(content, *names):
    """(type, value) of each named input `content` draws, by name."""
    return {
        name: (kind, value)
        for kind, name, value in INPUT.findall(content)
        if name in names
    }


def _marked(content, tag, *hooks):
    """Each `<tag>` carrying all of `hooks` as classes: [] when none is drawn."""
    return re.findall(element(tag, *hooks), content)


def _posted_to_new(client):
    counter = CountTypeFactory(title=TITLE)
    data = {"date": "1999-01-01", "quantity": 1, "count_type": counter.pk}
    url = counter_url("counts:new", counter)
    return client.post(url, data, headers={"HX-Request": "true"})


def _posted_to_its_record(url_name, data):
    def post(client):
        record = _count()
        url = reverse(url_name, kwargs={"pk": record.pk})
        posted = {**data, "count_type": record.count_type.pk}
        return client.post(url, posted, headers={"HX-Request": "true"})

    return post


@pytest.mark.parametrize(
    "post",
    [
        pytest.param(_posted_to_new, id="new"),
        pytest.param(
            _posted_to_its_record(
                "counts:update", {"date": "1999-01-01", "quantity": 2}
            ),
            id="update",
        ),
        pytest.param(_posted_to_its_record("counts:delete", {}), id="delete"),
    ],
)
@time_machine.travel(datetime(2000, 1, 1))
def test_a_record_form_reloads_the_open_tab(client_logged, post):
    response = post(client_logged)

    assert json.loads(response.headers["HX-Trigger"]) == {"reload": {}}


@time_machine.travel(datetime(2000, 1, 1))
def test_view_new_form_initial(client_logged, main_user):
    select_year(main_user, 1997)
    url = f"/counts/{CountTypeFactory(title=TITLE).pk}/new/"

    actual = client_logged.get(url).content.decode()

    assert form_posts_to(actual, "generic-form") == url
    assert (
        _inputs(actual, "date", "quantity"),
        re.findall(r'<select name="([^"]*)"', actual),
    ) == (
        {"date": ("text", "1997-01-01"), "quantity": ("text", "1")},
        ["count_type"],
    )


@pytest.mark.parametrize("lang", ["lt", "en"])
@pytest.mark.parametrize("quantity", ["100,5", "9" * 60])
def test_a_quantity_past_the_limit_is_refused_on_its_field(
    client_logged, main_user, quantity, lang
):
    counter = CountTypeFactory(title=TITLE)
    main_user.journal.lang = lang
    main_user.journal.save()
    data = {"date": "1999-01-01", "quantity": quantity, "count_type": counter.pk}

    response = client_logged.post(counter_url("counts:new", counter), data)

    content = response.content.decode()
    assert (
        field_errors(content),
        field_value(content, "quantity"),
        Count.objects.count(),
    ) == ([("quantity", quantity_at_most(100, lang))], quantity, 0)


def _post_new(client, count_type):
    url = counter_url("counts:new", count_type)
    return client.post(url, {**SAVED, "count_type": count_type.pk}, follow=True)


def _post_update(client, count_type):
    count = CountFactory(count_type=count_type, date=date(1999, 5, 5), quantity=5)
    url = reverse("counts:update", kwargs={"pk": count.pk})
    return client.post(url, {**SAVED, "count_type": count_type.pk}, follow=True)


def _list_the_data(client, count_type):
    CountFactory(count_type=count_type, date=date(1999, 1, 1), quantity=68)
    return client.get(counter_url("counts:tab_data", count_type))


@pytest.mark.parametrize(
    "act",
    [
        pytest.param(_post_new, id="new"),
        pytest.param(_post_update, id="update"),
        pytest.param(_list_the_data, id="data"),
    ],
)
def test_a_count_draws_its_row_whose_date_and_bin_open_its_forms(
    client_logged, main_user, act
):
    select_year(main_user, 1999)
    count_type = CountTypeFactory(title="Xxx")

    actual = act(client_logged, count_type).content.decode("utf-8")

    pk = Count.objects.get().pk
    update = f"/counts/update/{pk}/"
    acts = [(update, [(update, "Redaguoti"), (f"/counts/delete/{pk}/", "Trinti")])]
    assert {"row": COUNT_ROW.findall(actual), "acts": acts_both_ways(actual)} == {
        "row": [("1999-01-01", "68,0")],
        "acts": both_ways(acts),
    }


@pytest.mark.parametrize(
    "url, title",
    [
        pytest.param(
            lambda r: counter_url("counts:new", r.count_type),
            "Įrašas",
            id="new",
        ),
        pytest.param(
            lambda r: reverse("counts:update", kwargs={"pk": r.pk}),
            "Įrašas",
            id="update",
        ),
        pytest.param(
            lambda r: reverse("counts:delete", kwargs={"pk": r.pk}),
            "Trinti įrašą",
            id="delete",
        ),
        pytest.param(lambda r: reverse("counts:type_new"), "Skaitiklis", id="type_new"),
        pytest.param(
            lambda r: counter_url("counts:type_update", r.count_type),
            "Skaitiklis",
            id="type_update",
        ),
        pytest.param(
            lambda r: counter_url("counts:type_delete", r.count_type),
            "Ištrinti skaitiklį",
            id="type_delete",
        ),
    ],
)
def test_a_form_titles_its_modal_with_what_it_edits(client_logged, url, title):
    # a Record's forms say Record and a Counter's say Counter (counts CONTEXT.md)
    content = client_logged.get(url(_count())).content.decode()

    assert re.findall(
        rf"{element('h5', 'modal-title')}[^>]*>([^<]*)</h5>", content
    ) == [title]


def test_the_data_tab_heads_only_its_date_its_quantity_and_its_bins(
    client_logged, main_user
):
    select_year(main_user, 1999)
    count_type = CountTypeFactory(title="Xxx")

    actual = _list_the_data(client_logged, count_type).content.decode("utf-8")

    assert head_cells(actual) == [((), "Data"), ((), "Kiekis"), BIN_HEAD]


NO_TYPE = ("", "", PICK)
# the blank choice, preselected when no Counter of the user is
NO_TYPE_SELECTED = ("", " selected", PICK)


def _count_new_form():
    xxx = CountTypeFactory(title="XXX")
    zzz = CountTypeFactory(title="ZZZ")
    url = counter_url("counts:new", zzz)
    return (
        url,
        OPTIONS.findall,
        [
            NO_TYPE,
            (str(xxx.pk), "", "XXX"),
            (str(zzz.pk), " selected", "ZZZ"),
        ],
    )


# the URL's pk is the user's input: another user's Counter is preselected nowhere, and
# the choices are the user's own
def _count_new_form_of_another_users_counter():
    xxx = CountTypeFactory(title="Xxx")
    theirs = CountTypeFactory(
        title="Zzz", user__username="another", user__email="another@x.xx"
    )
    url = counter_url("counts:new", theirs)
    return (
        url,
        OPTIONS.findall,
        [NO_TYPE_SELECTED, (str(xxx.pk), "", "Xxx")],
    )


def _count_update_fields(content):
    return (
        field_value(content, "date"),
        field_value(content, "quantity"),
        OPTIONS.findall(content),
    )


def _count_update_form():
    zzz = CountTypeFactory(title="ZZZ")
    aaa = CountTypeFactory(title="AAA")
    count = CountFactory(count_type=zzz, date=date(1999, 2, 3), quantity=5)
    return (
        reverse("counts:update", kwargs={"pk": count.pk}),
        _count_update_fields,
        (
            "1999-02-03",
            "5.0",
            [
                NO_TYPE,
                (str(aaa.pk), "", "AAA"),
                (str(zzz.pk), " selected", "ZZZ"),
            ],
        ),
    )


def _count_delete_form():
    count = _count(date=date(1999, 2, 3), quantity=2)
    url = reverse("counts:delete", kwargs={"pk": count.pk})
    return url, delete_question, ["1999-02-03: 2.0"]


def _type_new_fields(content):
    """The empty title, then each input's (type, name) and each button's (type, id)."""
    return (
        field_value(content, "title"),
        re.findall(r'<input type="([^"]*)" name="([^"]*)"', content),
        re.findall(r'<button type="([^"]*)"(?: id="([^"]*)")?', content),
    )


def _type_new_form():
    return (
        reverse("counts:type_new"),
        _type_new_fields,
        (
            "",
            [("hidden", "csrfmiddlewaretoken"), ("hidden", "user"), ("text", "title")],
            [("button", ""), ("button", ""), ("submit", "_new"), ("submit", "_close")],
        ),
    )


def _type_update_form():
    count_type = CountTypeFactory(title="Kava")
    url = counter_url("counts:type_update", count_type)
    return url, lambda c: field_value(c, "title"), "Kava"


def _type_delete_form():
    count_type = CountTypeFactory(title="Kava")
    url = counter_url("counts:type_delete", count_type)
    return url, delete_question, ["Kava"]


@pytest.mark.parametrize(
    "load, form_id",
    [
        pytest.param(_count_new_form, "generic-form", id="count_new"),
        pytest.param(
            _count_new_form_of_another_users_counter,
            "generic-form",
            id="count_new_of_another_users_counter",
        ),
        pytest.param(_count_update_form, "generic-form", id="count_update"),
        pytest.param(_count_delete_form, "delete-form", id="count_delete"),
        pytest.param(_type_new_form, "generic-form", id="type_new"),
        pytest.param(_type_update_form, "generic-form", id="type_update"),
        pytest.param(_type_delete_form, "delete-form", id="type_delete"),
    ],
)
def test_a_form_loads_posting_to_its_own_url_holding_its_record(
    client_logged, load, form_id
):
    url, read, expected = load()

    actual = client_logged.get(url).content.decode("utf-8")

    assert form_posts_to(actual, form_id) == url
    assert read(actual) == expected


@pytest.mark.parametrize(
    "address, factory, model, send",
    [
        pytest.param(
            lambda record: reverse("counts:update", kwargs={"pk": record.pk}),
            CountFactory,
            Count,
            Client.get,
            id="count_update",
        ),
        pytest.param(
            lambda record: reverse("counts:delete", kwargs={"pk": record.pk}),
            CountFactory,
            Count,
            Client.get,
            id="count_delete",
        ),
        pytest.param(
            partial(counter_url, "counts:type_update"),
            CountTypeFactory,
            CountType,
            Client.get,
            id="type_update",
        ),
        pytest.param(
            partial(counter_url, "counts:type_delete"),
            CountTypeFactory,
            CountType,
            Client.get,
            id="type_delete",
        ),
        pytest.param(
            partial(counter_url, "counts:type_delete"),
            CountTypeFactory,
            CountType,
            Client.post,
            id="type_delete_posted",
        ),
    ],
)
def test_a_form_of_another_users_record_is_not_found(
    client_logged, second_user, address, factory, model, send
):
    obj = factory(user=second_user)

    response = send(client_logged, address(obj))

    assert (response.status_code, model.objects.count()) == (404, 1)


@pytest.mark.parametrize(
    "owner, landing",
    [
        pytest.param("own", (204, ["kept"]), id="own"),
        pytest.param("another", (404, ["kept", "posted"]), id="another_users"),
    ],
)
def test_a_delete_post_takes_only_its_owners_count(
    client_logged, main_user, second_user, owner, landing
):
    user = {"own": main_user, "another": second_user}[owner]
    kept = CountFactory(user=main_user)
    record = CountFactory(user=user)
    names = {kept.pk: "kept", record.pk: "posted"}

    url = reverse("counts:delete", kwargs={"pk": record.pk})
    response = client_logged.post(url)

    left = [names[count.pk] for count in Count.objects.order_by("pk")]
    assert (response.status_code, left) == landing


def _no_counter(_second_user):
    return reverse("counts:redirect")


def _empty_page(_second_user):
    return reverse("counts:empty")


# a Counter deleted since its address was saved
def _deleted_counter(_second_user):
    counter = CountTypeFactory(title="Zzz")
    url = counter_url("counts:index", counter)
    counter.delete()
    return url


# another user's Counter is one this user does not have
def _another_users_counter(second_user):
    counter = CountTypeFactory(title="Zzz", user=second_user)
    return counter_url("counts:index", counter)


@pytest.mark.parametrize(
    "titles, read, landing",
    [
        pytest.param(["XXX", "AAA"], PAGE_TITLE, ["AAA | Apžvalga"], id="first"),
        pytest.param([], ALERT, ["Jūs neturite skaitiklių."], id="empty"),
    ],
)
@pytest.mark.parametrize(
    "url_of",
    [
        pytest.param(_no_counter, id="redirect"),
        pytest.param(_empty_page, id="empty_page"),
        pytest.param(_deleted_counter, id="deleted_counter"),
        pytest.param(_another_users_counter, id="another_users_counter"),
    ],
)
def test_a_missing_counter_lands_on_the_first_counter_or_on_empty(
    client_logged, second_user, url_of, titles, read, landing
):
    for title in titles:
        CountTypeFactory(title=title)

    url = url_of(second_user)
    content = client_logged.get(url, follow=True).content.decode("utf-8")

    assert read.findall(content) == landing


# htmx draws a followed 302 in the open page, under the missing Counter's title
@pytest.mark.parametrize(
    "url_of, headers, landing",
    [
        pytest.param(
            _deleted_counter,
            {"HX-Request": "true"},
            (200, "", "/counts/", True),
            id="deleted_htmx",
        ),
        pytest.param(
            _another_users_counter,
            {"HX-Request": "true"},
            (200, "", "/counts/", True),
            id="another_users_htmx",
        ),
        pytest.param(
            _deleted_counter, {}, (302, "/counts/", "", True), id="deleted_page_load"
        ),
    ],
)
def test_a_missing_counters_tab_sends_the_whole_browser_away(
    client_logged, second_user, url_of, headers, landing
):
    CountTypeFactory(title="AAA")

    response = client_logged.get(url_of(second_user), headers=headers)

    assert (
        response.status_code,
        response.get("Location", ""),
        response.get("HX-Redirect", ""),
        "HX-Request" in response.get("Vary", "").split(", "),
    ) == landing


@pytest.mark.no_main_user
@pytest.mark.parametrize(
    "url_of",
    [
        pytest.param(lambda: reverse("counts:redirect"), id="redirect"),
        pytest.param(lambda: reverse("counts:empty"), id="empty"),
        pytest.param(
            lambda: counter_url("counts:index", CountTypeFactory()), id="index"
        ),
    ],
)
def test_user_not_logged(client, url_of):
    url = url_of()

    response = client.get(url)

    assert (response.status_code, response.get("Location", "")) == (
        302,
        f"/login/?next={url}",
    )


# the pk row is the control: the 404 rows are not a page that fails to render; a
# saved link to the old slug address 404s, no redirect (L3, Decision log 2026-11-24)
@pytest.mark.parametrize(
    "path, landing",
    [
        pytest.param(lambda c: f"/counts/{c.pk}/", (200, ["Kava | Apžvalga"]), id="pk"),
        pytest.param(lambda c: f"/counts/{c.slug}/", NOT_FOUND, id="slug_at_the_root"),
        pytest.param(
            lambda c: f"/counts/c/{c.slug}/", NOT_FOUND, id="old_slug_address"
        ),
    ],
)
def test_a_counter_is_addressed_by_its_pk_alone(client_logged, path, landing):
    counter = CountTypeFactory(title="Kava")

    response = client_logged.get(path(counter))

    assert (response.status_code, PAGE_TITLE.findall(response.content.decode())) == (
        landing
    )


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="page"),
        pytest.param({"HTTP_HX_REQUEST": "true"}, id="fragment"),
    ],
)
@pytest.mark.parametrize(
    "url_name, title, tab",
    [
        pytest.param("counts:tab_index", "Xxx", "Apžvalga", id="index"),
        pytest.param(
            "counts:tab_periodicity", "Xxx", "Periodiškumas", id="periodicity"
        ),
        pytest.param("counts:tab_history", "Xxx", "Istorija", id="history"),
        pytest.param("counts:tab_data", "Xxx", "Duomenys", id="data"),
        # a Counter named like a route opens its own page
        *[
            pytest.param("counts:index", name, "Apžvalga", id=f"named_{name}")
            for name in ["Data", "None", "Type", "History"]
        ],
    ],
)
def test_the_browser_title_reads_the_counter_over_the_open_tab(
    client_logged, url_name, title, tab, headers
):
    counter = CountTypeFactory(title=title)

    url = counter_url(url_name, counter)
    content = client_logged.get(url, **headers).content.decode()

    assert PAGE_TITLE.findall(content) == [f"{title} | {tab}"]


@pytest.mark.parametrize("tab", TABS, ids=[tab.name for tab in TABS])
@pytest.mark.parametrize(
    "headers", [{"HX-Request": "true"}, {}], ids=["fragment", "page"]
)
def test_only_the_open_tab_reloads_on_its_trigger(client_logged, headers, tab):
    xxx = CountTypeFactory(title="Xxx")
    url = counter_url(tab.url_name, xxx)

    content = client_logged.get(url, headers=headers).content.decode()

    listeners = re.findall(
        r'<div hx-get="([^"]*)" hx-target="([^"]*)" hx-trigger="([^"]*) from:body"'
        r' hx-sync="([^"]*)" id="tab-reload" data-tab="([^"]*)">',
        content,
    )
    assert (listeners, content.count(" from:body")) == (
        [(url, "#tab_content", "reload", "#tab_content:replace", tab.name)],
        1,
    )


def _bar_of(content):
    return content[re.search(element("div", "quick-add__bar"), content).start() :]


def _add_record_pill(content):
    """(url, the marks of a Tab or a listed act, label) of the quick-add bar's Add
    record pill."""
    return [
        (url, re.findall(r"\s(x-show|x-cloak|data-listed)\b", before + after), label)
        for before, url, after, label in re.findall(
            rf'({element("button", "quick-add__pill")}[^>]*)\shx-get="([^"]*)"'
            r"([^>]*)>([^<]*)</button>",
            quick_add_bar(content),
        )
    ]


def _counter_menu(content):
    """The Counter menu, and the (url, title) of each Counter it links."""
    bar = _bar_of(content)
    links = re.findall(r'<a\b[^>]*\bhref="([^"]+)">([^<]+)</a>', bar)
    return popover_menus(bar), links


def _counter_menu_marks(content):
    return re.findall(
        rf'{element("a", "active")}[^>]*\bhref="([^"]+)"', _bar_of(content)
    )


def _rename_and_delete_acts(content):
    """The url of each act on the page that renames or deletes a Counter."""
    return re.findall(r'\shx-get="(/counts/type/(?:update|delete)/[^"]*)"', content)


def _chart_theme(content):
    return re.findall(
        r'<script nonce="[^"]*" src="[^"]*js/(chart_paper\.js)">', content
    )


def _tabs_pushing_their_url(content):
    pushed = re.findall(
        r'<button\s+id="tab-([a-z]+)"[^>]*\srole="tab"[^>]*\shx-push-url="true"',
        content,
    )
    return pushed, content.count('hx-push-url="true"')


def _counter_titles(content):
    """The legacy page titles left, and the tag of each element that names Rūkymas,
    above the quick-add bar and from it on."""
    bar = _bar_of(content)
    naming = re.compile(r"<(\w+)[^>]*>\s*Rūkymas\s*<")
    return (
        _marked(content, "[a-z][a-z0-9]*", "counts-title"),
        naming.findall(content.removesuffix(bar)),
        naming.findall(bar),
    )


def _gap_strip(content: str) -> str:
    return re.search(rf"{element('div', 'gap-strip')}.*?</div>", content, re.S).group()


def _gap_strip_ruler(content: str) -> str:
    return re.search(
        rf"{element('div', 'gap-strip__ruler')}.*?</div>", content, re.S
    ).group()


def _ruler_months(content):
    return re.findall(r">([^<>]+)</span>", _gap_strip_ruler(content))


def _ticks_a_month(content):
    months = re.findall(
        element("span", "gap-strip__month") + r"[^>]*>(.*?)</span>",
        _gap_strip(content),
        re.S,
    )
    return [month.count("<i") for month in months]


def _gap_strips_around_the_calendar(content):
    """Whether each gap strip starts above the calendar, and the strips in it."""
    calendar = content.index('id="heat-card"')
    strips = [found.start() for found in re.finditer(hook("gap-strip"), content)]
    return (
        [start < calendar for start in strips],
        _marked(content[calendar:], "[a-z][a-z0-9]*", "gap-strip"),
    )


def _heat_card(content):
    return content[content.index('id="heat-card"') :]


def _calendar_day(calendar, day):
    """(the level classes, the aria-label) of the calendar's `day`."""
    found = re.search(
        rf'<i class="([^"]*)"[^>]*aria-label="({day}[^"]*)"', calendar
    ).groups()
    return hooks_of(found[0], *HEAT_LEVELS), found[1]


def _presence(content):
    """The level of Jan 2, which holds a record, and the legend's bounds."""
    calendar = _heat_card(content)
    bounds = re.search(
        rf"<span {hook('heat-legend__bounds')}><span>([^<]*)</span>"
        r"<span>([^<]*)</span></span>",
        calendar,
    ).groups()
    return _calendar_day(calendar, "1999-01-02")[0], bounds


def _empty_day_label(content):
    return re.findall(
        r'aria-label="1999-01-01, [^"]*"\s+data-label="([^"]*)"', _heat_card(content)
    )


@pytest.fixture(name="counters_overview", scope="module")
def fixture_counters_overview(django_db_setup, draw_once):
    with (
        time_machine.travel(datetime(1999, 7, 1)),
        draw_once(date(1999, 1, 1), year=1999) as (_, client),
    ):
        opened = CountTypeFactory(title="Rūkymas")
        other = CountTypeFactory(title="Yyy")
        CountFactory(count_type=opened, date=date(1999, 1, 2), quantity=99)
        content = client.get(counter_url("counts:index", opened)).content.decode()
        return content, opened, other


# each read of one Counter's overview: Rūkymas open, 99 counted on Jan 2, beside Yyy
@pytest.mark.parametrize(
    "read, expected_of",
    [
        # the Cards, and no legacy info row beside them
        pytest.param(
            lambda content: (
                [label for label, *_ in stat_cards(content)],
                _marked(content, "[a-z][a-z0-9]*", "info-row"),
            ),
            lambda opened, other: (["Šiais metais", "Iš viso", "Tarpas"], []),
            id="cards_and_no_info_row",
        ),
        # the Counter heads the page where only a reader hears it
        pytest.param(
            page_headings,
            lambda opened, other: [(("visually-hidden",), "Rūkymas")],
            id="heading",
        ),
        pytest.param(
            _add_record_pill,
            lambda opened, other: [
                (counter_url("counts:new", opened), [], "Pridėti įrašą")
            ],
            id="add_record_pill",
        ),
        pytest.param(
            _counter_menu,
            lambda opened, other: (
                {
                    "buttons": [("counter-menu", "Rūkymas")],
                    "menus": ["counter-menu"],
                },
                [
                    (counter_url("counts:index", opened), "Rūkymas"),
                    (counter_url("counts:index", other), "Yyy"),
                ],
            ),
            id="counter_menu_reads_the_open_counter_over_every_counter",
        ),
        pytest.param(
            _counter_menu_marks,
            lambda opened, other: [counter_url("counts:index", opened)],
            id="counter_menu_marks_the_open_counter",
        ),
        pytest.param(
            _rename_and_delete_acts,
            lambda opened, other: [
                counter_url("counts:type_update", opened),
                counter_url("counts:type_delete", opened),
            ],
            id="rename_and_delete_drawn_once",
        ),
        pytest.param(
            _chart_theme,
            lambda opened, other: ["chart_paper.js"],
            id="paper_chart_theme",
        ),
        pytest.param(
            nav_tabs,
            lambda opened, other: [
                ("index", f"/counts/{opened.pk}/index/", "Apžvalga"),
                ("periodicity", f"/counts/{opened.pk}/periodicity/", "Periodiškumas"),
                ("history", f"/counts/{opened.pk}/history/", "Istorija"),
                ("data", f"/counts/{opened.pk}/data/", "Duomenys"),
            ],
            id="tabs_link_their_urls_in_order",
        ),
        pytest.param(
            _tabs_pushing_their_url,
            lambda opened, other: (TAB_NAMES, 4),
            id="tabs_push_their_url",
        ),
        pytest.param(
            _counter_titles,
            # above it, the navbar's two links and the heading only a reader hears
            lambda opened, other: ([], ["a", "a", "h1"], ["button", "a"]),
            id="the_counter_named_in_the_navbar_the_heading_and_the_bar",
        ),
        pytest.param(
            _ruler_months,
            lambda opened, other: MONTH_NAMES,
            id="gap_strip_ruler_names_months_as_the_calendar_does",
        ),
        pytest.param(
            _ticks_a_month,
            lambda opened, other: DAYS_IN_1999,
            id="gap_strip_wraps_every_month",
        ),
        pytest.param(
            _gap_strips_around_the_calendar,
            lambda opened, other: ([True], []),
            id="gap_strip_above_the_calendar_panel_not_in_it",
        ),
        pytest.param(
            panel_heads,
            lambda opened, other: [("Tarpai", ""), ("Kalendorius", "")],
            id="panels_titled",
        ),
        pytest.param(
            _presence,
            lambda opened, other: (("l1",), ("0", "≥1")),
            id="calendar_draws_presence_at_one_level",
        ),
        pytest.param(
            _empty_day_label,
            lambda opened, other: ["1999-01-01\nĮrašų nėra"],
            id="calendar_empty_day_says_no_records",
        ),
    ],
)
def test_a_counters_overview_draws(counters_overview, read, expected_of):
    content, opened, other = counters_overview

    assert read(content) == expected_of(opened, other)


def test_index_counter_menu_puts_its_two_acts_under_a_divider(client_logged):
    obj = CountTypeFactory(title=TITLE)

    url = counter_url("counts:index", obj)
    bar = _bar_of(client_logged.get(url).content.decode())
    [menu] = re.findall(
        rf"{hook('dropdown-divider')}></span>(.*?)</div>", bar, re.S
    ) or [""]

    acts = [
        (dict(ATTRIBUTE.findall(attrs)), label)
        for attrs, label in re.findall(r"<button\b([^>]*)>([^<]*)</button>", menu)
    ]
    opens = {"type": "button", "hx-target": "#mainModal", "hx-sync": "this:drop"}
    assert acts == [
        (opens | {"hx-get": counter_url(url_name, obj)}, label)
        for url_name, label in (
            ("counts:type_update", "Pervadinti skaitiklį"),
            ("counts:type_delete", "Ištrinti skaitiklį"),
        )
    ]


def test_the_counter_menu_is_a_control_of_the_bar_drawn_once(client_logged):
    url = counter_url("counts:index", CountTypeFactory(title=TITLE))
    content = client_logged.get(url).content.decode()

    assert bar_controls(content) == ([(("dropdown",), "")], 1, [])


def test_index_counter_menu_query_count_does_not_grow_with_the_counters(client_logged):
    xxx = CountTypeFactory(title="Xxx")
    CountTypeFactory(title="B")
    url = counter_url("counts:index", xxx)
    two = count_queries(lambda: client_logged.get(url))

    for title in ("C", "D", "E", "F"):
        CountTypeFactory(title=title)
    six = count_queries(lambda: client_logged.get(url))

    assert six == two


@pytest.mark.parametrize(
    "url_name, selected",
    [
        pytest.param(
            "counts:tab_index", ["true", "false", "false", "false"], id="index"
        ),
        pytest.param(
            "counts:tab_periodicity",
            ["false", "true", "false", "false"],
            id="periodicity",
        ),
        pytest.param(
            "counts:tab_history", ["false", "false", "true", "false"], id="history"
        ),
        pytest.param("counts:tab_data", ["false", "false", "false", "true"], id="data"),
    ],
)
def test_nav_marks_the_open_tab(client_logged, url_name, selected):
    xxx = CountTypeFactory(title="Xxx")

    url = counter_url(url_name, xxx)
    content = client_logged.get(url).content.decode()

    marks = re.findall(
        r'<button\s+id="tab-([a-z]+)"[^>]*\srole="tab"[^>]*\saria-selected="([a-z]+)"',
        content,
    )
    assert (
        marks,
        content.count('role="tab"'),
        content.count('aria-selected="true"'),
    ) == (list(zip(TAB_NAMES, selected, strict=True)), 4, 1)


@pytest.mark.parametrize(
    "headers, whole",
    [
        pytest.param({}, True, id="page"),
        pytest.param({"HX-Request": "true"}, False, id="fragment"),
    ],
)
def test_a_tab_url_returns_the_whole_page_or_the_fragment_alone(
    client_logged, headers, whole
):
    xxx = CountTypeFactory(title="Xxx")

    url = counter_url("counts:tab_history", xxx)
    content = client_logged.get(url, headers=headers).content.decode()

    assert paper_page_parts(content) == {
        "bundle": whole,
        "subnav": whole,
        "quick-add": whole,
        "sticky headers": whole,
        "tab panel": whole,
    }


@pytest.mark.parametrize(
    "url_name, charts",
    [
        pytest.param("counts:tab_index", [], id="index_leaves_them_to_periodicity"),
        pytest.param(
            "counts:tab_periodicity",
            ["weekdays", "months", "histogram"],
            id="periodicity_leaves_the_years_to_history",
        ),
        pytest.param("counts:tab_history", ["years"], id="history_draws_the_years"),
    ],
)
def test_a_tab_draws_only_its_own_pooled_charts(client_logged, url_name, charts):
    record = _count()

    url = counter_url(url_name, record.count_type)
    content = client_logged.get(url).content.decode()

    assert CHART.findall(content) == charts


@time_machine.travel(datetime(1999, 7, 18))
def test_index_cards_read_the_selected_year_not_the_running_one(
    client_logged, main_user
):
    select_year(main_user, 1998)
    record = _count(date=date(1998, 5, 1), quantity=2)
    _count(date=date(1999, 7, 8), quantity=3)

    url = counter_url("counts:index", record.count_type)
    content = client_logged.get(url).content.decode("utf-8")

    assert [card[:2] for card in stat_cards(content)] == [
        ("Šiais metais", "2"),
        ("Iš viso", "5"),
        ("Tarpas", "&mdash;"),
    ]


def _calendar(client_logged, counter):
    url = counter_url("counts:index", counter)
    return _heat_card(client_logged.get(url).content.decode("utf-8"))


@time_machine.travel(datetime(1999, 1, 1))
def test_index_calendar_gap_from_previous_year(client_logged, main_user):
    select_year(main_user, 1999)
    record = _count(date=date(1998, 1, 1), quantity=1)
    _count(date=date(1999, 1, 2), quantity=1)

    day = _calendar_day(_calendar(client_logged, record.count_type), "1999-01-02")

    assert day[1] == "1999-01-02, Kiekis: 1,0, Tarpas: 366d."


def _calendar_levels(content: str) -> list:
    calendar = _heat_card(content)
    return [_calendar_day(calendar, day)[0] for day in ("1999-01-02", "1999-01-03")]


# the Kava Record is on Jan 2, another Counter's on Jan 3
@time_machine.travel(datetime(1999, 1, 10))
@pytest.mark.parametrize(
    "url_name, read, expected",
    [
        pytest.param(
            "counts:tab_data", COUNT_ROW.findall, [("1999-01-02", "1,0")], id="data"
        ),
        pytest.param(
            "counts:index", _calendar_levels, [("l1",), ("l0",)], id="calendar"
        ),
    ],
)
def test_a_counters_tabs_read_its_own_records_alone(
    client_logged, url_name, read, expected
):
    counter = CountTypeFactory(title=TITLE)
    CountFactory(count_type=counter, date=date(1999, 1, 2), quantity=1)
    CountFactory(
        count_type=CountTypeFactory(title="Arbata"), date=date(1999, 1, 3), quantity=1
    )

    url = counter_url(url_name, counter)
    content = client_logged.get(url).content.decode("utf-8")

    assert read(content) == expected


# Jan 2 is the year's day 2; Mar 4 its day 63, or 64 in a leap year
@pytest.mark.parametrize(
    "year, days, hits",
    [
        pytest.param(1999, 365, [2, 63], id="common"),
        pytest.param(2000, 366, [2, 64], id="leap"),
    ],
)
def test_index_gap_strip_draws_one_tick_a_day_marking_the_days_with_records(
    client_logged, main_user, year, days, hits
):
    select_year(main_user, year)
    record = _count(date=date(year, 1, 2))
    _count(date=date(year, 3, 4))

    url = counter_url("counts:index", record.count_type)
    with time_machine.travel(datetime(year, 7, 1)):
        strip = _gap_strip(client_logged.get(url).content.decode("utf-8"))

    ticks = re.findall(r"<i\b[^>]*>", strip)
    hit = re.compile(element("i", "hit"))
    assert (
        len(ticks),
        [day for day, tick in enumerate(ticks, start=1) if hit.match(tick)],
    ) == (days, hits)


@pytest.mark.parametrize(
    "day",
    [
        pytest.param(date(1999, 1, 1), id="records"),
        pytest.param(date(1974, 1, 1), id="empty_year"),
    ],
)
@pytest.mark.parametrize("records", [2, 6])
def test_data_reads_the_counts_once(client_logged, day, records):
    counter = CountTypeFactory(title=TITLE)
    CountFactory.create_batch(records, date=day, count_type=counter)

    url = counter_url("counts:tab_data", counter)
    with CaptureQueriesContext(connection) as queries:
        client_logged.get(url)

    reads = [q["sql"] for q in queries if 'FROM "counts_count"' in q["sql"]]
    assert len(reads) == 1


def _notices(content):
    """The paper notices a page draws, and the legacy alerts left on it."""
    return (
        ALERT.findall(content),
        _marked(content, "[a-z][a-z0-9]*", "alert-warning"),
    )


NOTHING_IN_2000 = (["2000 metais įrašų nėra."], [])


def _data_url(counter):
    return counter_url("counts:tab_data", counter)


def _history_url(counter):
    return counter_url("counts:tab_history", counter)


# drawn only for a user with no Counter
def _empty_page_url(counter):
    counter.delete()
    return reverse("counts:empty")


@pytest.mark.parametrize(
    "url_of, records, read, expected",
    [
        pytest.param(
            _data_url,
            [date(1974, 1, 1)],
            _notices,
            NOTHING_IN_2000,
            id="data_records_in_another_year",
        ),
        pytest.param(
            _data_url, [], _notices, NOTHING_IN_2000, id="data_no_records_at_all"
        ),
        pytest.param(
            _history_url, [], _notices, NOTHING_IN_2000, id="history_no_records_at_all"
        ),
        pytest.param(
            _empty_page_url,
            [],
            _notices,
            (["Jūs neturite skaitiklių."], []),
            id="no_counters_page",
        ),
        pytest.param(_empty_page_url, [], bar_parts, ONE_BAR, id="no_counters_bar"),
        pytest.param(_empty_page_url, [], bundles, ONE_BUNDLE, id="no_counters_bundle"),
        pytest.param(
            _history_url,
            [],
            stat_cards,
            [
                ("Iš viso", "&mdash;", "Įrašų nėra"),
                ("Metų", "&mdash;", "Įrašų nėra"),
                ("Vidutiniai metai", "&mdash;", "Įrašų nėra"),
            ],
            id="history_empty_cards",
        ),
    ],
)
def test_an_empty_page_draws(client_logged, main_user, url_of, records, read, expected):
    select_year(main_user, 2000)
    counter = CountTypeFactory(title=TITLE)
    for day in records:
        _count(date=day)

    actual = client_logged.get(url_of(counter)).content.decode("utf-8")

    assert read(actual) == expected


def test_the_empty_page_offers_to_add_a_counter(client_logged, second_user):
    # another user's Counter is none of this one's
    CountTypeFactory(user=second_user)

    content = client_logged.get(reverse("counts:empty")).content.decode()

    assert re.findall(
        element("button", "button-secondary")
        + r'(?=[^>]*\shx-target="#mainModal")(?=[^>]*\shx-sync="this:drop")'
        + r'[^>]*\shx-get="([^"]*)"[^>]*>([^<]*)</button>',
        content,
    ) == [(reverse("counts:type_new"), "Pridėti skaitiklį")]


def test_history_chart_years(client_logged):
    obj = CountTypeFactory(title=TITLE)
    _count(date=date(1998, 5, 1), quantity=2)
    _count(date=date(1999, 1, 1), quantity=1)
    _count(date=date(1999, 3, 1), quantity=3)

    url = counter_url("counts:tab_history", obj)
    content = client_logged.get(url).content.decode("utf-8")

    assert chart_data(content, "years") == {
        "data": [2.0, 4.0],
        "categories": [1998, 1999],
    }


POOLED_PANELS = ["Savaitės dienos", "Mėnesiai", "Tarpų dažnis, dienomis"]


@pytest.mark.parametrize(
    "url_name, years, panels",
    [
        pytest.param(
            "counts:tab_history", (1997, 1999), [("Metai", "1997–1999")], id="history"
        ),
        pytest.param(
            "counts:tab_periodicity",
            (1997, 1999),
            [(title, "1997–1999") for title in POOLED_PANELS],
            id="periodicity",
        ),
        pytest.param(
            "counts:tab_periodicity",
            (1999,),
            [(title, "1999") for title in POOLED_PANELS],
            id="periodicity_of_a_single_year",
        ),
    ],
)
def test_a_lifetime_panel_is_titled_by_the_years_it_spans(
    client_logged, url_name, years, panels
):
    counter = CountTypeFactory(title=TITLE)
    for year in years:
        CountFactory(count_type=counter, date=date(year, 1, 1))

    url = counter_url(url_name, counter)
    content = client_logged.get(url).content.decode("utf-8")

    assert panel_heads(content) == panels


def _type_new():
    return reverse("counts:type_new"), {"title": "XXX"}


def _type_update():
    count_type = CountTypeFactory(title="Kava")
    CountFactory(count_type=count_type)
    return counter_url("counts:type_update", count_type), {"title": "YYY"}


@pytest.mark.parametrize(
    "act, titles, records_under",
    [
        pytest.param(_type_new, ["XXX"], [], id="new"),
        # renamed in place: no second counter beside it, its record still under it
        pytest.param(_type_update, ["YYY"], ["YYY"], id="update"),
    ],
)
def test_a_counter_form_saves_its_title(client_logged, act, titles, records_under):
    url, data = act()

    client_logged.post(url, data, follow=True)

    assert (
        list(CountType.objects.values_list("title", flat=True)),
        list(Count.objects.values_list("count_type__title", flat=True)),
    ) == (titles, records_under)


def _type_delete():
    count_type = CountTypeFactory(title="Kava")
    return counter_url("counts:type_delete", count_type), {"confirm": "Kava"}


# another app's page, as htmx names it
ELSEWHERE = {"HX-Current-URL": "http://testserver/expenses/import/"}


def _new_counter_page():
    return counter_url("counts:index", CountType.objects.get(title="XXX"))


# a renamed counter keeps its pk, so its address; a deleted one has none left, so
# htmx is sent to counts:redirect; both whatever page they are sent from
@pytest.mark.parametrize(
    "act, page, landing",
    [
        # the act makes or renames the Counter, so the row finds it by its title
        pytest.param(
            _type_new,
            {},
            _new_counter_page,
            id="new",
        ),
        pytest.param(
            _type_update,
            ELSEWHERE,
            lambda: counter_url("counts:index", CountType.objects.get(title="YYY")),
            id="update",
        ),
        pytest.param(
            _type_delete, ELSEWHERE, lambda: reverse("counts:redirect"), id="delete"
        ),
    ],
)
def test_a_counter_form_redirects_htmx_to_its_counter_or_after_a_delete_to_the_first(
    client_logged, act, page, landing
):
    url, data = act()

    response = client_logged.post(url, data, headers={"HX-Request": "true", **page})

    assert response.headers.get("HX-Redirect", "") == landing()


@pytest.mark.parametrize(
    "page, status, landing",
    [
        pytest.param(
            "http://testserver/expenses/import/", 204, lambda: "", id="import"
        ),
        pytest.param("http://testserver/", 204, lambda: "", id="overview"),
        pytest.param(
            "http://testserver/counts/{pk}/", 200, _new_counter_page, id="counter"
        ),
        pytest.param(
            "http://testserver/counts/{pk}/data/", 200, _new_counter_page, id="tab"
        ),
        pytest.param(
            "http://testserver/counts/none/", 200, _new_counter_page, id="empty"
        ),
        # its path is not read, so the save lands as with no page named
        pytest.param(
            "http://elsewhere.lt/expenses/import/",
            200,
            _new_counter_page,
            id="another_origin",
        ),
    ],
)
def test_a_new_counter_opens_only_from_a_counters_page(
    client_logged, page, status, landing
):
    kept = CountTypeFactory(title="Kava")
    url, data = _type_new()

    response = client_logged.post(
        url,
        data,
        headers={"HX-Request": "true", "HX-Current-URL": page.format(pk=kept.pk)},
    )

    assert (
        response.status_code,
        response.headers.get("HX-Redirect", ""),
        sorted(CountType.objects.values_list("title", flat=True)),
    ) == (status, landing(), ["Kava", "XXX"])


# a Counters page opens the Counter added on it
@pytest.mark.parametrize(
    "path, listeners",
    [
        pytest.param("/incomes/", ["/counts/menu/"], id="another_page"),
        pytest.param("/counts/none/", [], id="a_counters_page"),
    ],
)
def test_another_apps_page_waits_for_a_new_counter(client_logged, path, listeners):
    content = client_logged.get(path).content.decode()

    assert (
        re.findall(r'<div hx-get="([^"]*)" hx-trigger="afterType\b', content)
        == listeners
    )


# in the bar and in *Daugiau*: it is drawn over a menu that marks the open section
@pytest.mark.parametrize(
    "page, marks",
    [
        pytest.param("/counts/7/", 2, id="a_counters_page"),
        pytest.param("/incomes/", 0, id="another_page"),
    ],
)
def test_the_fetched_menu_marks_the_open_section(client_logged, page, marks):
    CountTypeFactory(title="Kava")
    headers = {"HX-Request": "true", "HX-Current-URL": f"http://testserver{page}"}

    response = client_logged.get(reverse("counts:menu"), headers=headers)

    assert len(re.findall(hook("active"), response.content.decode())) == marks


# the bar's item, then the column of *Daugiau*: each its name's link, then its Counters
def test_the_main_menus_counters_are_fetched_unlit(
    client_logged, main_user, second_user
):
    mine = CountTypeFactory(title="<b>Kava</b>", user=main_user)
    CountTypeFactory(title="Theirs", user=second_user)

    content = client_logged.get(reverse("counts:menu")).content.decode()

    parts = re.findall(r"<hx-partial\b.*?</hx-partial>", content, re.S)
    link = r'<a[^>]*\shref="([^"]*)"[^>]*>\s*([^<]*?)\s*</a>'
    listed = [
        ("/counts/", "Kiek"),
        (counter_url("counts:index", mine), "&lt;b&gt;Kava&lt;/b&gt;"),
    ]
    assert (
        [re.findall(link, part) for part in parts],
        re.findall(hook("active"), content),
    ) == ([listed, listed], [])


def test_a_confirmed_counter_delete_reads_its_counter_once(client_logged):
    url, data = _type_delete()

    reads = count_queries(
        lambda: client_logged.post(url, data, headers={"HX-Request": "true"}),
        starting_with="SELECT",
        containing='FROM "counts_counttype"',
    )

    assert reads == 1


@pytest.mark.parametrize(
    "days, warning",
    [
        pytest.param(
            [date(1974, 1, 1), date(1999, 1, 1)],
            ["Ištrynus Kava bus ištrinti ir 2 įrašai, sukurti nuo 1974."],
            id="two_records",
        ),
        pytest.param(
            [date(1974, 1, 1)],
            ["Ištrynus Kava bus ištrintas ir 1 įrašas, sukurtas nuo 1974."],
            id="one_record",
        ),
        pytest.param(
            [date(year, 1, 1) for year in range(1974, 1984)],
            ["Ištrynus Kava bus ištrinta ir 10 įrašų, sukurtų nuo 1974."],
            id="ten_records",
        ),
        # no records: the question alone stands above the typed title
        pytest.param([], [], id="none"),
    ],
)
def test_a_counter_delete_names_the_records_it_takes_above_the_title_to_type(
    client_logged, days, warning
):
    obj = CountTypeFactory(title="Kava")
    for day in days:
        CountFactory(count_type=obj, date=day)
    # another Counter's Record is neither counted nor dated here
    CountFactory(count_type=CountTypeFactory(title="Arbata"), date=date(1960, 1, 1))

    url = counter_url("counts:type_delete", obj)
    actual = client_logged.get(url).content.decode("utf-8")

    above_the_title = re.search(r"<form\b.*?<label", actual, re.S)[0]
    assert re.findall(r"<p>\s*((?:(?!<p>).)*?)\s*</p>", above_the_title, re.S) == [
        "Ar tikrai norite ištrinti: <strong>Kava</strong>?",
        *warning,
    ]


def _counter_delete_form():
    return counter_url("counts:type_delete", CountTypeFactory(title="Kava"))


def _record_delete_form():
    return reverse("counts:delete", kwargs={"pk": _count().pk})


@pytest.mark.parametrize(
    "load, expected",
    [
        pytest.param(
            _counter_delete_form,
            (
                [("delete-confirm", "confirm")],
                ["Įrašykite skaitiklio pavadinimą"],
                ["typed !== 'Kava'"],
                ["{ typed: '' }"],
            ),
            id="counter",
        ),
        pytest.param(_record_delete_form, ([], [], [], []), id="record"),
    ],
)
def test_a_delete_form_asks_for_the_typed_title_of_a_counter_alone(
    client_logged, load, expected
):
    actual = client_logged.get(load()).content.decode("utf-8")

    assert (
        re.findall(r'<input\b[^>]*\sid="(delete-confirm)" name="(confirm)"', actual),
        re.findall(r'<label\b[^>]*\sfor="delete-confirm">([^<]*)</label>', actual),
        re.findall(r'<button type="submit"[^>]*\s:disabled="([^"]*)"', actual),
        re.findall(r'<[a-z][a-z0-9]*\b[^>]*\sx-data="([^"]*)"', actual),
    ) == expected


@pytest.mark.parametrize(
    "data, left",
    [
        pytest.param({}, ["Arbata", TITLE], id="no_title"),
        pytest.param({"confirm": "Not It"}, ["Arbata", TITLE], id="wrong"),
        pytest.param({"confirm": TITLE}, ["Arbata"], id="its_title"),
    ],
)
def test_a_counter_delete_takes_its_records_on_its_typed_title_alone(
    client_logged, data, left
):
    counter = CountTypeFactory(title=TITLE)
    CountFactory(count_type=counter)
    # the user's other Counter keeps its Record
    CountFactory(count_type=CountTypeFactory(title="Arbata"))

    url = counter_url("counts:type_delete", counter)
    client_logged.post(url, data)

    assert (
        sorted(CountType.objects.values_list("title", flat=True)),
        sorted(Count.objects.values_list("count_type__title", flat=True)),
    ) == (left, left)


def test_data_draws_its_table_shell(client_logged):
    record = _count()
    url = counter_url("counts:tab_data", record.count_type)

    actual = client_logged.get(url).content.decode("utf-8")

    assert _marked(actual, "table", "main", "striped", "hover", "sticky-table") == [
        "<table"
    ]
