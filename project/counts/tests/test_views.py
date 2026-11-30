import json
import re
from datetime import date, datetime

import pytest
import time_machine
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from ...core.lib.translation import month_names
from ...core.tests.utils import (
    OPTIONS,
    chart_data,
    count_queries,
    delete_question,
    element,
    field_errors,
    field_value,
    form_posts_to,
    hook,
    hooks_of,
    nav_tabs,
    page_headings,
    paper_page_parts,
    row_forms,
    stat_cards,
)
from ..models import Count, CountType
from ..tabs import TABS
from .factories import CountFactory, CountTypeFactory

pytestmark = pytest.mark.django_db

# a count row's date and quantity cells
COUNT_ROW = re.compile(
    rf"<td {hook('main__date')}>([^<]*)</td>\s*<td {hook('main__figure')}>([^<]*)</td>"
)
SAVED = {"date": "1999-01-01", "quantity": 68}
HEAT_LEVELS = ("l0", "l1", "l2", "l3", "l4")
# the counter the tests seed their counts under
TITLE = "Kava"
# (type, name, value) of each input a form draws
INPUT = re.compile(r'<input type="([^"]*)" name="([^"]*)"(?: value="([^"]*)")?')
ALERT = re.compile(rf"<div {hook('alert')}>\s*([^<]*?)\s*</div>")
PAGE_TITLE = re.compile(r"<title>([^<]*)</title>")
PANEL_TITLE = re.compile(rf"<h2 {hook('panel__title')}>([^<]*)</h2>")
CHART = re.compile(r'<div id="chart-([a-z-]+)-container">')
TAB_NAMES = ["index", "periodicity", "history", "data"]
MODAL_ACT = re.compile(
    r'<button type="button" hx-get="([^"]*)" hx-target="#mainModal">([^<]*)</button>'
)


def _count(**kwargs):
    return CountFactory(count_type__title=TITLE, **kwargs)


def _url_of(url_name, title=TITLE):
    """`url_name`'s address for the Counter titled `title`, which is its pk."""
    pk = CountType.objects.get(title=title).pk
    return reverse(url_name, kwargs={"pk": pk})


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


@pytest.mark.parametrize(
    "tab, expected",
    [
        ("index", "reloadIndex"),
        ("data", "reloadData"),
        ("history", "reloadHistory"),
        ("xxx", "reloadData"),
    ],
)
@time_machine.travel(datetime(2000, 1, 1))
def test_view_new_reloads_the_tab_it_was_opened_from(client_logged, tab, expected):
    x = CountTypeFactory(title=TITLE)

    data = {"date": "1999-01-01", "quantity": 1, "count_type": x.pk}
    url = reverse("counts:new", kwargs={"pk": x.pk, "tab": tab})
    response = client_logged.post(url, data, headers={"HX-Request": "true"})

    assert json.loads(response.headers["HX-Trigger"]) == {expected: {}}


@pytest.mark.parametrize(
    "url_name, data",
    [
        pytest.param(
            "counts:update", {"date": "1999-01-01", "quantity": 2}, id="update"
        ),
        pytest.param("counts:delete", {}, id="delete"),
    ],
)
@time_machine.travel(datetime(2000, 1, 1))
def test_view_update_and_delete_reload_the_data_tab(client_logged, url_name, data):
    x = _count()

    url = reverse(url_name, kwargs={"pk": x.pk})
    response = client_logged.post(
        url, {**data, "count_type": x.count_type.pk}, headers={"HX-Request": "true"}
    )

    assert json.loads(response.headers["HX-Trigger"]) == {"reloadData": {}}


@pytest.mark.parametrize(
    "tab_sent, tab_actual",
    [
        ("index", "index"),
        ("data", "data"),
        ("history", "history"),
        ("xxx", "index"),
    ],
)
@time_machine.travel(datetime(2000, 1, 1))
def test_view_new_form_initial(client_logged, tab_sent, tab_actual):
    x = CountTypeFactory(title=TITLE)

    url = reverse("counts:new", kwargs={"pk": x.pk, "tab": tab_sent})
    response = client_logged.get(url)
    actual = response.content.decode("utf-8")

    url = reverse("counts:new", kwargs={"pk": x.pk, "tab": tab_actual})

    assert (
        form_posts_to(actual, "generic-form", url),
        _inputs(actual, "date", "quantity"),
        re.findall(r'<select name="([^"]*)"', actual),
    ) == (
        True,
        {"date": ("text", "1999-01-01"), "quantity": ("number", "1")},
        ["count_type"],
    )


def _post_new(client, count_type):
    url = reverse("counts:new", kwargs={"pk": count_type.pk, "tab": "data"})
    return client.post(url, {**SAVED, "count_type": count_type.pk}, follow=True)


def _post_update(client, count_type):
    count = CountFactory(count_type=count_type, date=date(1999, 5, 5), quantity=5)
    url = reverse("counts:update", kwargs={"pk": count.pk})
    return client.post(url, {**SAVED, "count_type": count_type.pk}, follow=True)


def _list_the_data(client, count_type):
    CountFactory(count_type=count_type, date=date(1999, 1, 1), quantity=68)
    return client.get(reverse("counts:tab_data", kwargs={"pk": count_type.pk}))


@pytest.mark.parametrize(
    "act",
    [
        pytest.param(_post_new, id="new"),
        pytest.param(_post_update, id="update"),
        pytest.param(_list_the_data, id="data"),
    ],
)
def test_a_count_draws_its_row_with_its_own_forms(client_logged, act):
    count_type = CountTypeFactory(title="Xxx")

    actual = act(client_logged, count_type).content.decode("utf-8")

    pk = Count.objects.get().pk
    update = f"/counts/update/{pk}/"
    assert (COUNT_ROW.findall(actual), row_forms(actual)) == (
        [("1999-01-01", "68,0")],
        [(update, [("edit-col", update), ("delete-col", f"/counts/delete/{pk}/")])],
    )


NO_TYPE = ("", "", "- Pasirinkti -")
# the blank choice, preselected when no Counter of the user is
NO_TYPE_SELECTED = ("", " selected", "- Pasirinkti -")


def _count_new_form():
    xxx = CountTypeFactory(title="XXX")
    zzz = CountTypeFactory(title="ZZZ")
    url = reverse("counts:new", kwargs={"pk": zzz.pk, "tab": "data"})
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
    url = reverse("counts:new", kwargs={"pk": theirs.pk, "tab": "data"})
    return (
        url,
        OPTIONS.findall,
        [NO_TYPE_SELECTED, (str(xxx.pk), "", "Xxx")],
    )


def _count_update_form():
    zzz = CountTypeFactory(title="ZZZ")
    aaa = CountTypeFactory(title="AAA")
    count = CountFactory(count_type=zzz)
    return (
        reverse("counts:update", kwargs={"pk": count.pk}),
        OPTIONS.findall,
        [
            NO_TYPE,
            (str(aaa.pk), "", "AAA"),
            (str(zzz.pk), " selected", "ZZZ"),
        ],
    )


def _count_delete_form():
    count = _count(date=date(1999, 2, 3), quantity=2)
    url = reverse("counts:delete", kwargs={"pk": count.pk})
    return url, delete_question, ["1999-02-03: 2.0"]


def _type_new_form():
    return reverse("counts:type_new"), lambda c: field_value(c, "title"), ""


def _type_update_form():
    count_type = CountTypeFactory(title="Kava")
    url = reverse("counts:type_update", kwargs={"pk": count_type.pk})
    return url, lambda c: field_value(c, "title"), "Kava"


def _type_delete_form():
    count_type = CountTypeFactory(title="Kava")
    url = reverse("counts:type_delete", kwargs={"pk": count_type.pk})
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

    assert (form_posts_to(actual, form_id, url), read(actual)) == (True, expected)


@pytest.mark.parametrize(
    "url, data, errors, model",
    [
        pytest.param(
            "/counts/1/new/data/",
            {"date": -2, "quantity": "x"},
            [
                ("date", "Įveskite tinkamą datą."),
                ("count_type", "Šis laukas yra privalomas."),
                ("quantity", "Įveskite skaičių."),
            ],
            Count,
            id="count",
        ),
        pytest.param(
            "/counts/type/new/",
            {"title": "X"},
            [
                (
                    "title",
                    "Įsitikinkite, kad reikšmė sudaryta iš nemažiau kaip 3 ženklų "
                    "(dabartinis ilgis 1).",
                )
            ],
            CountType,
            id="type",
        ),
    ],
)
def test_an_invalid_post_names_each_error_and_saves_nothing(
    client_logged, url, data, errors, model
):
    actual = client_logged.post(url, data).content.decode("utf-8")

    assert (field_errors(actual), model.objects.exists()) == (errors, False)


def test_view_delete(client_logged):
    p = _count()

    url = reverse("counts:delete", kwargs={"pk": p.pk})
    response = client_logged.post(url)

    assert (response.status_code, Count.objects.exists()) == (204, False)


@pytest.mark.parametrize(
    "url_name, factory, model, send",
    [
        pytest.param(
            "counts:update", CountFactory, Count, Client.get, id="count_update"
        ),
        pytest.param(
            "counts:delete", CountFactory, Count, Client.get, id="count_delete"
        ),
        pytest.param(
            "counts:delete", CountFactory, Count, Client.post, id="count_delete_posted"
        ),
        pytest.param(
            "counts:type_update",
            CountTypeFactory,
            CountType,
            Client.get,
            id="type_update",
        ),
        pytest.param(
            "counts:type_delete",
            CountTypeFactory,
            CountType,
            Client.get,
            id="type_delete",
        ),
        pytest.param(
            "counts:type_delete",
            CountTypeFactory,
            CountType,
            Client.post,
            id="type_delete_posted",
        ),
    ],
)
def test_a_form_of_another_users_record_is_not_found(
    client_logged, second_user, url_name, factory, model, send
):
    obj = factory(user=second_user)

    response = send(client_logged, reverse(url_name, kwargs={"pk": obj.pk}))

    assert (response.status_code, model.objects.count()) == (404, 1)


def _no_counter(_second_user):
    return reverse("counts:redirect")


# a Counter deleted since its address was saved
def _deleted_counter(_second_user):
    counter = CountTypeFactory(title="Zzz")
    url = reverse("counts:index", kwargs={"pk": counter.pk})
    counter.delete()
    return url


# another user's Counter is one this user does not have
def _another_users_counter(second_user):
    counter = CountTypeFactory(title="Zzz", user=second_user)
    return reverse("counts:index", kwargs={"pk": counter.pk})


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


@pytest.mark.no_main_user
@pytest.mark.parametrize(
    "url_name, kwargs",
    [
        pytest.param("counts:redirect", {}, id="redirect"),
        pytest.param("counts:empty", {}, id="empty"),
        pytest.param("counts:index", {"pk": 1}, id="index"),
    ],
)
def test_user_not_logged(client, url_name, kwargs):
    url = reverse(url_name, kwargs=kwargs)

    response = client.get(url)

    assert (response.status_code, response.get("Location", "")) == (
        302,
        f"/login/?next={url}",
    )


# the pk row is the control: the 404 rows are not a page that fails to render; a
# saved link to the old slug address 404s, no redirect (L3, Decision log 2026-11-24)
@pytest.mark.parametrize(
    "path, status",
    [
        pytest.param(lambda c: f"/counts/{c.pk}/", 200, id="pk"),
        pytest.param(lambda c: f"/counts/{c.slug}/", 404, id="slug_at_the_root"),
        pytest.param(lambda c: f"/counts/c/{c.slug}/", 404, id="old_slug_address"),
    ],
)
def test_a_counter_is_addressed_by_its_pk_alone(client_logged, path, status):
    counter = CountTypeFactory(title="Kava")

    response = client_logged.get(path(counter))

    assert response.status_code == status


@pytest.mark.parametrize("title", ["Data", "None", "Type", "History"])
def test_a_counter_named_like_a_route_opens_its_own_page(title, client_logged):
    obj = CountTypeFactory(title=title)

    url = reverse("counts:index", kwargs={"pk": obj.pk})
    content = client_logged.get(url).content.decode("utf-8")

    assert f"<title>{title} | Apžvalga</title>" in content


def test_index_heads_the_page_with_the_counter_where_only_a_reader_hears_it(
    client_logged,
):
    obj = CountTypeFactory(title="Rūkymas")

    url = reverse("counts:index", kwargs={"pk": obj.pk})
    content = client_logged.get(url).content.decode("utf-8")

    assert page_headings(content) == [(("visually-hidden",), "Rūkymas")]


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="page"),
        pytest.param({"HTTP_HX_REQUEST": "true"}, id="fragment"),
    ],
)
@pytest.mark.parametrize(
    "url_name, title",
    [
        pytest.param("counts:tab_index", "Apžvalga", id="index"),
        pytest.param("counts:tab_periodicity", "Periodiškumas", id="periodicity"),
        pytest.param("counts:tab_data", "Duomenys", id="data"),
    ],
)
def test_index_names_the_open_tab_and_the_counter_in_the_browser_title(
    client_logged, url_name, title, headers
):
    obj = CountTypeFactory(title="Xxx")

    url = reverse(url_name, kwargs={"pk": obj.pk})
    content = client_logged.get(url, **headers).content.decode()

    assert f"<title>Xxx | {title}</title>" in content


@pytest.mark.parametrize("tab", TABS, ids=[tab.name for tab in TABS])
@pytest.mark.parametrize(
    "headers", [{"HX-Request": "true"}, {}], ids=["fragment", "page"]
)
def test_only_the_open_tab_reloads_on_its_trigger(client_logged, headers, tab):
    CountTypeFactory(title="Xxx")
    url = _url_of(tab.url_name, "Xxx")

    content = client_logged.get(url, headers=headers).content.decode()

    listeners = re.findall(
        r'<div hx-get="([^"]*)" hx-target="([^"]*)" hx-trigger="([^"]*) from:body">',
        content,
    )
    assert (listeners, content.count(" from:body")) == (
        [(url, "#tab_content", tab.reload_trigger)],
        1,
    )


def test_index_add_record_pill_opens_the_form_for_whichever_tab_is_open(client_logged):
    count_type = CountTypeFactory(title="Kava")

    url = reverse("counts:index", kwargs={"pk": count_type.pk})
    content = client_logged.get(url).content.decode()

    late_bound = reverse("counts:new", kwargs={"pk": count_type.pk, "tab": "TAB"})

    assert re.findall(
        rf'{element("button", "quick-add__pill")}[^>]*\sdata-url="([^"]*)"'
        r"[^>]*>([^<]*)</button>",
        content,
    ) == [(late_bound, "Pridėti įrašą")]


def _quick_add_bar(client_logged, title=TITLE):
    url = _url_of("counts:index", title)
    content = client_logged.get(url).content.decode()

    return content[re.search(element("div", "quick-add__bar"), content).start() :]


def _menu_button(bar):
    return re.findall(rf"<button {hook('dropdown__btn')}>([^<]*)</button>", bar)


def test_index_counter_menu_reads_the_open_counter_over_every_counter(client_logged):
    CountTypeFactory(title="Xxx")
    CountTypeFactory(title="Yyy")

    bar = _quick_add_bar(client_logged, "Xxx")

    links = re.findall(r'<a\b[^>]*\bhref="([^"]+)">([^<]+)</a>', bar)
    assert (_menu_button(bar), links) == (
        ["Xxx"],
        [
            (_url_of("counts:index", "Xxx"), "Xxx"),
            (_url_of("counts:index", "Yyy"), "Yyy"),
        ],
    )


def test_index_counter_menu_marks_the_open_counter(client_logged):
    CountTypeFactory(title="Xxx")
    CountTypeFactory(title="Yyy")

    bar = _quick_add_bar(client_logged, "Xxx")

    marked = re.findall(rf'{element("a", "active")}[^>]*\bhref="([^"]+)"', bar)
    assert marked == [_url_of("counts:index", "Xxx")]


def test_index_counter_menu_puts_the_three_counter_acts_under_a_divider(
    client_logged,
):
    obj = CountTypeFactory(title=TITLE)

    bar = _quick_add_bar(client_logged)
    menu = re.search(rf"{hook('dropdown-divider')}></span>(.*?)</div>", bar, re.S)[1]

    assert MODAL_ACT.findall(menu) == [
        (reverse("counts:type_update", kwargs={"pk": obj.pk}), "Pervadinti skaitiklį"),
        (reverse("counts:type_delete", kwargs={"pk": obj.pk}), "Ištrinti skaitiklį"),
        (reverse("counts:type_new"), "Pridėti skaitiklį"),
    ]


@pytest.mark.parametrize("legacy", ["button-danger", "counter-name"])
def test_index_counter_menu_replaces_the_rename_and_delete_buttons(
    client_logged, legacy
):
    CountTypeFactory(title=TITLE)

    bar = _quick_add_bar(client_logged)

    assert _marked(bar, "[a-z][a-z0-9]*", legacy) == []


def test_index_counter_menu_query_count_does_not_grow_with_the_counters(client_logged):
    for title in ("Xxx", "B"):
        CountTypeFactory(title=title)
    url = _url_of("counts:index", "Xxx")
    two = count_queries(lambda: client_logged.get(url))

    for title in ("C", "D", "E", "F"):
        CountTypeFactory(title=title)
    six = count_queries(lambda: client_logged.get(url))

    assert six == two


def test_index_loads_the_paper_chart_theme(client_logged):
    CountTypeFactory(title=TITLE)

    url = _url_of("counts:index")

    content = client_logged.get(url).content.decode()

    assert re.findall(
        r'<script nonce="[^"]*" src="[^"]*js/(chart_paper\.js)">', content
    ) == ["chart_paper.js"]


def test_index_tabs_link_their_urls_in_order(client_logged):
    pk = CountTypeFactory(title="Xxx").pk

    url = reverse("counts:index", kwargs={"pk": pk})
    content = client_logged.get(url).content.decode()
    assert nav_tabs(content) == [
        ("index", f"/counts/{pk}/index/", "Apžvalga"),
        ("periodicity", f"/counts/{pk}/periodicity/", "Periodiškumas"),
        ("history", f"/counts/{pk}/history/", "Istorija"),
        ("data", f"/counts/{pk}/data/", "Duomenys"),
    ]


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
    CountTypeFactory(title="Xxx")

    url = _url_of(url_name, "Xxx")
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


def test_nav_tabs_push_their_url(client_logged):
    CountTypeFactory(title="Xxx")

    url = _url_of("counts:index", "Xxx")
    content = client_logged.get(url).content.decode()

    pushed = re.findall(
        r'<button\s+id="tab-([a-z]+)"[^>]*\srole="tab"[^>]*\shx-push-url="true"',
        content,
    )
    assert (pushed, content.count('hx-push-url="true"')) == (TAB_NAMES, 4)


def test_the_page_names_the_counter_in_the_quick_add_bar_alone(client_logged):
    CountTypeFactory(title="Xxx")

    url = _url_of("counts:index", "Xxx")
    content = client_logged.get(url).content.decode()

    assert (
        _marked(content, "[a-z][a-z0-9]*", "counts-title"),
        _menu_button(content).count("Xxx"),
    ) == (
        [],
        1,
    )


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
    CountTypeFactory(title="Xxx")

    url = _url_of("counts:tab_history", "Xxx")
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
    ],
)
def test_a_tab_draws_only_its_own_pooled_charts(client_logged, url_name, charts):
    _count()

    url = _url_of(url_name)
    content = client_logged.get(url).content.decode()

    assert CHART.findall(content) == charts


@time_machine.travel(datetime(1999, 7, 18))
def test_index_draws_the_overview_cards(client_logged):
    _count(date=date(1999, 7, 8), quantity=3)

    url = _url_of("counts:index")
    content = client_logged.get(url).content.decode("utf-8")

    assert (
        [label for label, *_ in stat_cards(content)],
        _marked(content, "[a-z][a-z0-9]*", "info-row"),
    ) == (["Šiais metais", "Iš viso", "Tarpas"], [])


@time_machine.travel(datetime(1999, 7, 18))
def test_index_cards_read_the_selected_year_not_the_running_one(
    client_logged, main_user
):
    main_user.year = 1998
    main_user.save()
    _count(date=date(1998, 5, 1), quantity=2)
    _count(date=date(1999, 7, 8), quantity=3)

    url = _url_of("counts:index")
    content = client_logged.get(url).content.decode("utf-8")

    assert [card[:2] for card in stat_cards(content)] == [
        ("Šiais metais", "2"),
        ("Iš viso", "5"),
        ("Tarpas", "&mdash;"),
    ]


@time_machine.travel(datetime(1999, 1, 1))
def test_index_draws_the_calendar(client_logged):
    _count()

    url = _url_of("counts:index")
    content = client_logged.get(url).content.decode()

    assert re.findall(
        rf'{element("div", "heat-card")}[^>]* id="([^"]*)">', content
    ) == ["heat-card"]


def _calendar(client_logged):
    url = _url_of("counts:index")
    content = client_logged.get(url).content.decode("utf-8")
    return content[content.index('id="heat-card"') :]


def _calendar_day(calendar, day):
    """(the level classes, the aria-label) of the calendar's `day`."""
    found = re.search(
        rf'<i class="([^"]*)"[^>]*aria-label="({day}[^"]*)"', calendar
    ).groups()
    return hooks_of(found[0], *HEAT_LEVELS), found[1]


@time_machine.travel(datetime(1999, 1, 1))
def test_index_calendar_gap_from_previous_year(client_logged):
    _count(date=date(1998, 1, 1), quantity=1)
    _count(date=date(1999, 1, 2), quantity=1)

    day = _calendar_day(_calendar(client_logged), "1999-01-02")

    assert day[1] == "1999-01-02, Kiekis: 1.0, Tarpas: 366d."


@time_machine.travel(datetime(1999, 1, 10))
def test_index_calendar_draws_presence_at_one_level(client_logged):
    _count(date=date(1999, 1, 2), quantity=99)

    calendar = _calendar(client_logged)

    bounds = re.search(
        rf"<span {hook('heat-legend__bounds')}><span>([^<]*)</span>"
        r"<span>([^<]*)</span></span>",
        calendar,
    ).groups()
    assert (_calendar_day(calendar, "1999-01-02")[0], bounds) == (("l1",), ("0", "≥1"))


def _gap_strip(content: str) -> str:
    return re.search(rf"{element('div', 'gap-strip')}.*?</div>", content, re.S).group()


@pytest.mark.parametrize(
    "year, days",
    [
        pytest.param(1999, 365, id="common"),
        pytest.param(2000, 366, id="leap"),
    ],
)
def test_index_gap_strip_draws_one_tick_a_day(client_logged, main_user, year, days):
    main_user.year = year
    main_user.save()
    _count(date=date(year, 1, 2))
    _count(date=date(year, 3, 4))

    url = _url_of("counts:index")
    with time_machine.travel(datetime(year, 7, 1)):
        strip = _gap_strip(client_logged.get(url).content.decode("utf-8"))

    assert (strip.count("<i"), len(_marked(strip, "i", "hit"))) == (days, 2)


def _gap_strip_ruler(content: str) -> str:
    return re.search(
        rf"{element('div', 'gap-strip__ruler')}.*?</div>", content, re.S
    ).group()


@time_machine.travel(datetime(1999, 7, 1))
def test_index_gap_strip_ruler_names_months_as_the_calendar_does(client_logged):
    _count(date=date(1999, 1, 2))

    url = _url_of("counts:index")
    ruler = _gap_strip_ruler(client_logged.get(url).content.decode("utf-8"))

    assert re.findall(r">([^<>]+)</span>", ruler) == list(month_names().values())


@time_machine.travel(datetime(1999, 7, 1))
def test_index_gap_strip_wraps_every_month(client_logged):
    _count(date=date(1999, 1, 2))

    url = _url_of("counts:index")
    strip = _gap_strip(client_logged.get(url).content.decode("utf-8"))

    assert len(re.findall(element("span", "gap-strip__month"), strip)) == 12


@time_machine.travel(datetime(1999, 7, 1))
def test_index_gap_strip_is_drawn_above_the_calendar_panel_not_in_it(client_logged):
    _count(date=date(1999, 1, 2))

    url = _url_of("counts:index")
    content = client_logged.get(url).content.decode("utf-8")
    calendar = content.index('id="heat-card"')

    strips = [found.start() for found in re.finditer(hook("gap-strip"), content)]
    assert (
        [start < calendar for start in strips],
        _marked(content[calendar:], "[a-z][a-z0-9]*", "gap-strip"),
    ) == ([True], [])


@time_machine.travel(datetime(1999, 7, 1))
def test_index_panels_are_titled(client_logged):
    _count(date=date(1999, 1, 2))

    url = _url_of("counts:index")
    content = client_logged.get(url).content.decode("utf-8")

    assert PANEL_TITLE.findall(content) == ["Tarpai", "Kalendorius"]


@time_machine.travel(datetime(1999, 1, 10))
def test_index_calendar_empty_day_says_no_records(client_logged):
    _count(date=date(1999, 1, 2))

    calendar = _calendar(client_logged)

    assert re.search(
        r'aria-label="1999-01-01, [^"]*"\s+data-label="([^"]*)"', calendar
    )[1] == ("1999-01-01\nĮrašų nėra")


@pytest.mark.parametrize(
    "day",
    [
        pytest.param(date(1999, 1, 1), id="records"),
        pytest.param(date(1974, 1, 1), id="empty_year"),
    ],
)
@pytest.mark.parametrize("records", [2, 6])
def test_data_reads_the_counts_once(client_logged, day, records):
    CountFactory.create_batch(records, date=day, count_type__title=TITLE)

    url = _url_of("counts:tab_data")
    with CaptureQueriesContext(connection) as queries:
        client_logged.get(url)

    reads = [q["sql"] for q in queries if 'FROM "counts_count"' in q["sql"]]
    assert len(reads) == 1


@pytest.mark.parametrize(
    "url_name, records",
    [
        pytest.param(
            "counts:tab_data", [date(1974, 1, 1)], id="data_records_in_another_year"
        ),
        pytest.param("counts:tab_data", [], id="data_no_records_at_all"),
        pytest.param("counts:tab_history", [], id="history_no_records_at_all"),
    ],
)
def test_an_empty_year_names_the_year(client_logged, main_user, url_name, records):
    main_user.year = 2000
    main_user.save()
    CountTypeFactory(title=TITLE)
    for day in records:
        _count(date=day)

    url = _url_of(url_name)
    actual = client_logged.get(url).content.decode("utf-8")

    assert ALERT.findall(actual) == ["2000 metais įrašų nėra."]


@pytest.mark.parametrize(
    "url_of",
    [
        pytest.param(lambda: _url_of("counts:tab_data"), id="data"),
        pytest.param(lambda: _url_of("counts:tab_history"), id="history"),
        pytest.param(lambda: reverse("counts:empty"), id="empty"),
    ],
)
def test_each_empty_counts_page_draws_the_paper_notice_not_the_legacy_alert(
    client_logged, url_of
):
    CountTypeFactory(title=TITLE)

    actual = client_logged.get(url_of()).content.decode()

    assert (
        len(ALERT.findall(actual)),
        _marked(actual, "[a-z][a-z0-9]*", "alert-warning"),
    ) == (1, [])


def test_history_of_a_counter_with_no_records_renders_its_empty_cards(
    client_logged, main_user
):
    main_user.year = 2000
    main_user.save()
    CountTypeFactory(title=TITLE)

    url = _url_of("counts:tab_history")
    content = client_logged.get(url).content.decode("utf-8")

    assert stat_cards(content) == [
        ("Iš viso", "&mdash;", "Įrašų nėra"),
        ("Metų", "&mdash;", "Įrašų nėra"),
        ("Vidutiniai metai", "&mdash;", "Įrašų nėra"),
    ]


def test_history_chart_years(client_logged):
    obj = CountTypeFactory(title=TITLE)
    _count(date=date(1998, 5, 1), quantity=2)
    _count(date=date(1999, 1, 1), quantity=1)
    _count(date=date(1999, 3, 1), quantity=3)

    url = reverse("counts:tab_history", kwargs={"pk": obj.pk})
    content = client_logged.get(url).content.decode("utf-8")

    assert (CHART.findall(content), chart_data(content, "years")) == (
        ["years"],
        {"data": [2.0, 4.0], "categories": [1998, 1999]},
    )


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
def test_a_pooled_panel_is_titled_by_the_years_it_spans(
    client_logged, url_name, years, panels
):
    for year in years:
        _count(date=date(year, 1, 1))

    url = _url_of(url_name)
    content = client_logged.get(url).content.decode("utf-8")

    assert (
        re.findall(
            rf"<h2 {hook('panel__title')}>([^<]*)</h2>\s*"
            rf"<p {hook('panel__subtitle')}>([^<]*)</p>",
            content,
        )
        == panels
    )


def test_count_type_new_form_fields(client_logged):
    url = reverse("counts:type_new")
    actual = client_logged.get(url).content.decode()

    assert (
        re.findall(r'<input type="([^"]*)" name="([^"]*)"', actual),
        re.findall(r'<button type="([^"]*)"(?: id="([^"]*)")?', actual),
    ) == (
        [("hidden", "csrfmiddlewaretoken"), ("hidden", "user"), ("text", "title")],
        [("button", ""), ("submit", "_new"), ("submit", "_close"), ("button", "")],
    )


def _type_new():
    return reverse("counts:type_new"), {"title": "XXX"}


def _type_update():
    count_type = CountTypeFactory(title="Kava")
    CountFactory(count_type=count_type)
    return reverse("counts:type_update", kwargs={"pk": count_type.pk}), {"title": "YYY"}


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
    return reverse("counts:type_delete", kwargs={"pk": count_type.pk}), {
        "confirm": "Kava"
    }


# a renamed counter keeps its pk, so its address; a deleted one has none left, so
# htmx is sent to counts:redirect
@pytest.mark.parametrize(
    "act, landing",
    [
        pytest.param(_type_new, lambda: _url_of("counts:index", "XXX"), id="new"),
        pytest.param(_type_update, lambda: _url_of("counts:index", "YYY"), id="update"),
        pytest.param(_type_delete, lambda: reverse("counts:redirect"), id="delete"),
    ],
)
def test_a_counter_form_redirects_htmx_to_its_counter_or_after_a_delete_to_the_first(
    client_logged, act, landing
):
    url, data = act()

    response = client_logged.post(url, data, headers={"HX-Request": "true"})

    assert response.headers.get("HX-Redirect", "") == landing()


def test_a_confirmed_counter_delete_reads_its_counter_once(client_logged):
    url, data = _type_delete()

    reads = count_queries(
        lambda: client_logged.post(url, data, headers={"HX-Request": "true"}),
        starting_with="SELECT",
        containing='FROM "counts_counttype"',
    )

    assert reads == 1


@pytest.mark.parametrize(
    "days, paragraphs",
    [
        pytest.param(
            [date(1974, 1, 1), date(1999, 1, 1)],
            [
                "Ar tikrai norite ištrinti: <strong>Kava</strong>?",
                "Ištrynus Kava bus ištrinta ir 2 įrašų, sukurtų nuo 1974.",
            ],
            id="its_records",
        ),
        # no records: the question alone stands above the typed title
        pytest.param(
            [], ["Ar tikrai norite ištrinti: <strong>Kava</strong>?"], id="none"
        ),
    ],
)
def test_a_counter_delete_names_the_records_it_takes_above_the_title_to_type(
    client_logged, days, paragraphs
):
    obj = CountTypeFactory(title="Kava")
    for day in days:
        CountFactory(count_type=obj, date=day)

    url = reverse("counts:type_delete", kwargs={"pk": obj.pk})
    actual = client_logged.get(url).content.decode("utf-8")

    above_the_title = re.search(r"<form\b.*?<label", actual, re.S)[0]
    assert (
        re.findall(r"<p>\s*((?:(?!<p>).)*?)\s*</p>", above_the_title, re.S)
        == paragraphs
    )


def test_count_type_delete_form_asks_for_the_typed_title(client_logged):
    obj = CountTypeFactory(title="Kava")

    url = reverse("counts:type_delete", kwargs={"pk": obj.pk})
    actual = client_logged.get(url).content.decode("utf-8")

    assert (
        re.findall(r'<input\b[^>]*\sname="(confirm)"', actual),
        re.findall(r'<label for="delete-confirm">([^<]*)</label>', actual),
        re.findall(r'<button type="submit"[^>]*\s:disabled="([^"]*)"', actual),
    ) == (["confirm"], ["Įrašykite skaitiklio pavadinimą"], ["typed !== 'Kava'"])


@pytest.mark.parametrize(
    "data",
    [pytest.param({}, id="no_title"), pytest.param({"confirm": "Not It"}, id="wrong")],
)
def test_a_counter_delete_without_its_title_deletes_nothing(client_logged, data):
    _type = CountTypeFactory(title=TITLE)
    CountFactory(count_type=_type)

    url = reverse("counts:type_delete", kwargs={"pk": _type.pk})
    client_logged.post(url, data)

    assert (CountType.objects.count(), Count.objects.count()) == (1, 1)


def test_count_type_delete(client_logged):
    _type = CountTypeFactory(title=TITLE)
    CountFactory(count_type=_type)

    url = reverse("counts:type_delete", kwargs={"pk": _type.pk})

    client_logged.post(url, {"confirm": _type.title})

    assert (CountType.objects.exists(), Count.objects.exists()) == (False, False)


def test_a_record_delete_asks_for_no_typed_title(client_logged):
    obj = _count()

    url = reverse("counts:delete", kwargs={"pk": obj.pk})
    actual = client_logged.get(url).content.decode("utf-8")

    assert (
        re.findall(r'<input\b[^>]*\sname="(confirm)"', actual),
        re.findall(r'<[a-z][a-z0-9]*\b[^>]*\s(x-data)="', actual),
    ) == ([], [])


def test_empty_says_the_user_has_no_counters(client_logged):
    url = reverse("counts:empty")
    actual = client_logged.get(url).content.decode("utf-8")

    assert ALERT.findall(actual) == ["Jūs neturite skaitiklių."]


def test_count_type_delete_confirm_field_is_marked_as_dangerous(client_logged):
    obj = CountTypeFactory(title=TITLE)

    url = reverse("counts:type_delete", kwargs={"pk": obj.pk})
    actual = client_logged.get(url).content.decode("utf-8")

    assert re.findall(
        rf'{element("input", "input-danger")}[^>]*\bname="([^"]*)"', actual
    ) == ["confirm"]


def test_data_draws_its_table_shell(client_logged):
    _count()
    url = _url_of("counts:tab_data")

    actual = client_logged.get(url).content.decode("utf-8")

    assert (
        len(_marked(actual, "table", "main", "striped", "hover", "sticky-table")) == 1
    )
