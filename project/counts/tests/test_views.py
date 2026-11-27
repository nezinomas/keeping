import json
import re
from datetime import date, datetime

import pytest
import time_machine
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from ...core.lib.translation import month_names
from ...core.tests.utils import (
    count_queries,
    edit_row_opening,
    element,
    field_errors,
    form_posts_to,
    hook,
    hooks_of,
    page_headings,
    row_forms,
    stat_cards,
)
from ...users.views import Login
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
    x = CountTypeFactory()

    data = {"date": "1999-01-01", "quantity": 1, "count_type": x.pk}
    url = reverse("counts:new", kwargs={"slug": x.slug, "tab": tab})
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
    x = CountFactory()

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
    x = CountTypeFactory()

    url = reverse("counts:new", kwargs={"slug": x.slug, "tab": tab_sent})
    response = client_logged.get(url)
    actual = response.content.decode("utf-8")

    url = reverse("counts:new", kwargs={"slug": x.slug, "tab": tab_actual})

    assert form_posts_to(actual, "generic-form", url)
    assert '<input type="text" name="date" value="1999-01-01"' in actual
    assert '<select name="count_type"' in actual
    assert '<input type="number" name="quantity" value="1"' in actual


def _post_new(client, count_type):
    url = reverse("counts:new", kwargs={"slug": count_type.slug, "tab": "data"})
    return client.post(url, {**SAVED, "count_type": count_type.pk}, follow=True)


def _post_update(client, count_type):
    count = CountFactory(count_type=count_type, date=date(1999, 5, 5), quantity=5)
    url = reverse("counts:update", kwargs={"pk": count.pk})
    return client.post(url, {**SAVED, "count_type": count_type.pk}, follow=True)


def _list_the_data(client, count_type):
    CountFactory(count_type=count_type, date=date(1999, 1, 1), quantity=68)
    return client.get(reverse("counts:tab_data", kwargs={"slug": count_type.slug}))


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


def _count_new_form():
    xxx = CountTypeFactory(title="XXX")
    zzz = CountTypeFactory(title="ZZZ")
    return reverse("counts:new", kwargs={"slug": "zzz", "tab": "data"}), [
        rf'<option value="{xxx.pk}">XXX</option>',
        rf'<option value="{zzz.pk}" selected>ZZZ</option>',
    ]


def _count_update_form():
    zzz = CountTypeFactory(title="ZZZ")
    aaa = CountTypeFactory(title="AAA")
    count = CountFactory(count_type=zzz)
    return reverse("counts:update", kwargs={"pk": count.pk}), [
        rf'<option value="{zzz.pk}" selected>ZZZ</option>',
        rf'<option value="{aaa.pk}">AAA</option>',
    ]


def _count_delete_form():
    count = CountFactory(date=date(1999, 2, 3), quantity=2)
    return reverse("counts:delete", kwargs={"pk": count.pk}), [
        r"Ar tikrai norite ištrinti: <strong>1999-02-03: 2.0</strong>\?"
    ]


def _type_new_form():
    return reverse("counts:type_new"), []


def _type_update_form():
    count_type = CountTypeFactory(title="Kava")
    return reverse("counts:type_update", kwargs={"pk": count_type.pk}), [
        '<input type="text" name="title" value="Kava"'
    ]


def _type_delete_form():
    count_type = CountTypeFactory(title="Kava")
    return reverse("counts:type_delete", kwargs={"pk": count_type.pk}), [
        r"Ar tikrai norite ištrinti: <strong>Kava</strong>\?"
    ]


@pytest.mark.parametrize(
    "load, form_id",
    [
        pytest.param(_count_new_form, "generic-form", id="count_new"),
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
    url, expected = load()

    actual = client_logged.get(url).content.decode("utf-8")

    assert form_posts_to(actual, form_id, url)
    assert [pattern for pattern in expected if not re.search(pattern, actual)] == []


@pytest.mark.parametrize(
    "url, data, errors, model",
    [
        pytest.param(
            "/counts/c/count-type/new/data/",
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
    p = CountFactory()

    url = reverse("counts:delete", kwargs={"pk": p.pk})
    response = client_logged.post(url)

    assert response.status_code == 204
    assert Count.objects.all().count() == 0


@pytest.mark.parametrize(
    "url_name, factory",
    [
        pytest.param("counts:update", CountFactory, id="count_update"),
        pytest.param("counts:delete", CountFactory, id="count_delete"),
        pytest.param("counts:type_update", CountTypeFactory, id="type_update"),
        pytest.param("counts:type_delete", CountTypeFactory, id="type_delete"),
    ],
)
def test_a_form_of_another_users_record_is_not_found(
    client_logged, second_user, url_name, factory
):
    obj = factory(user=second_user)

    response = client_logged.get(reverse(url_name, kwargs={"pk": obj.pk}))

    assert response.status_code == 404


@pytest.mark.parametrize(
    "url_name, factory, model",
    [
        pytest.param("counts:delete", CountFactory, Count, id="count"),
        pytest.param("counts:type_delete", CountTypeFactory, CountType, id="type"),
    ],
)
def test_a_delete_of_another_users_record_deletes_nothing(
    client_logged, second_user, url_name, factory, model
):
    obj = factory(user=second_user)

    client_logged.post(reverse(url_name, kwargs={"pk": obj.pk}))

    assert model.objects.count() == 1


@pytest.mark.parametrize(
    "titles, landing",
    [
        pytest.param(["XXX", "AAA"], "<title>AAA | Apžvalga</title>", id="first"),
        pytest.param(
            [],
            rf"<div {hook('alert')}>Jūs neturite skaitiklių\.</div>",
            id="empty",
        ),
    ],
)
@pytest.mark.parametrize(
    "url_name, kwargs",
    [
        pytest.param("counts:redirect", {}, id="redirect"),
        pytest.param("counts:index", {"slug": "unknown"}, id="unknown_counter"),
    ],
)
def test_a_missing_counter_lands_on_the_first_counter_or_on_empty(
    client_logged, url_name, kwargs, titles, landing
):
    for title in titles:
        CountTypeFactory(title=title)

    url = reverse(url_name, kwargs=kwargs)
    content = client_logged.get(url, follow=True).content.decode("utf-8")

    assert re.search(landing, content)


@pytest.mark.no_main_user
@pytest.mark.parametrize(
    "url_name, kwargs",
    [
        pytest.param("counts:redirect", {}, id="redirect"),
        pytest.param("counts:empty", {}, id="empty"),
        pytest.param("counts:index", {"slug": "xxx"}, id="index"),
    ],
)
def test_user_not_logged(client, url_name, kwargs):
    response = client.get(reverse(url_name, kwargs=kwargs), follow=True)

    assert response.resolver_match.func.view_class is Login


@pytest.mark.parametrize("title", ["Data", "None", "Type", "History"])
def test_a_counter_named_like_a_route_opens_its_own_page(title, client_logged):
    obj = CountTypeFactory(title=title)

    url = reverse("counts:index", kwargs={"slug": obj.slug})
    content = client_logged.get(url).content.decode("utf-8")

    assert f"<title>{title} | Apžvalga</title>" in content


def test_index_heads_the_page_with_the_counter_where_only_a_reader_hears_it(
    client_logged,
):
    obj = CountTypeFactory(title="Rūkymas")

    url = reverse("counts:index", kwargs={"slug": obj.slug})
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

    url = reverse(url_name, kwargs={"slug": obj.slug})
    content = client_logged.get(url, **headers).content.decode()

    assert f"<title>Xxx | {title}</title>" in content


@pytest.mark.parametrize("tab", TABS, ids=[tab.name for tab in TABS])
@pytest.mark.parametrize(
    "headers", [{"HX-Request": "true"}, {}], ids=["fragment", "page"]
)
def test_only_the_open_tab_reloads_on_its_trigger(client_logged, headers, tab):
    CountTypeFactory(title="Xxx")
    url = reverse(tab.url_name, kwargs={"slug": "xxx"})

    content = client_logged.get(url, headers=headers).content.decode()

    listener = (
        f'hx-get="{url}" hx-target="#tab_content" '
        f'hx-trigger="{tab.reload_trigger} from:body"'
    )
    assert listener in content
    assert content.count(" from:body") == 1


def test_index_add_record_pill_opens_the_form_for_whichever_tab_is_open(client_logged):
    count_type = CountTypeFactory(title="Kava")

    url = reverse("counts:index", kwargs={"slug": count_type.slug})
    content = client_logged.get(url).content.decode()

    late_bound = reverse("counts:new", kwargs={"slug": "kava", "tab": "TAB"})

    assert re.search(
        rf'{element("button", "quick-add__pill")}[^>]*\sdata-url="{late_bound}"'
        r"[^>]*>Pridėti įrašą</button>",
        content,
    )


def _quick_add_bar(client_logged, slug="count-type"):
    url = reverse("counts:index", kwargs={"slug": slug})
    content = client_logged.get(url).content.decode()

    return content[re.search(element("div", "quick-add__bar"), content).start() :]


def _menu_button(bar):
    return re.findall(rf"<button {hook('dropdown__btn')}>([^<]*)</button>", bar)


def test_index_counter_menu_reads_the_open_counter_over_every_counter(client_logged):
    CountTypeFactory(title="Xxx")
    CountTypeFactory(title="Yyy")

    bar = _quick_add_bar(client_logged, "xxx")

    links = re.findall(r'<a\b[^>]*\bhref="([^"]+)">([^<]+)</a>', bar)
    assert (_menu_button(bar), links) == (
        ["Xxx"],
        [
            (reverse("counts:index", kwargs={"slug": "xxx"}), "Xxx"),
            (reverse("counts:index", kwargs={"slug": "yyy"}), "Yyy"),
        ],
    )


def test_index_counter_menu_marks_the_open_counter(client_logged):
    CountTypeFactory(title="Xxx")
    CountTypeFactory(title="Yyy")

    bar = _quick_add_bar(client_logged, "xxx")

    marked = re.findall(rf'{element("a", "active")}[^>]*\bhref="([^"]+)"', bar)
    assert marked == [reverse("counts:index", kwargs={"slug": "xxx"})]


@pytest.mark.parametrize(
    "url_name, takes_pk",
    [
        pytest.param("counts:type_update", True, id="rename"),
        pytest.param("counts:type_delete", True, id="delete"),
        pytest.param("counts:type_new", False, id="add"),
    ],
)
def test_index_counter_menu_puts_the_three_counter_acts_under_a_divider(
    client_logged, url_name, takes_pk
):
    obj = CountTypeFactory()
    url = reverse(url_name, kwargs={"pk": obj.pk} if takes_pk else {})

    bar = _quick_add_bar(client_logged)
    act = rf'<button type="button" hx-get="{url}" hx-target="#mainModal">'

    assert re.search(rf"{hook('dropdown-divider')}.*{act}", bar, re.S)


@pytest.mark.parametrize("legacy", ["button-danger", "counter-name"])
def test_index_counter_menu_replaces_the_rename_and_delete_buttons(
    client_logged, legacy
):
    CountTypeFactory()

    bar = _quick_add_bar(client_logged)

    assert not re.search(hook(legacy), bar)


def test_index_counter_menu_query_count_does_not_grow_with_the_counters(client_logged):
    for title in ("Xxx", "B"):
        CountTypeFactory(title=title)
    url = reverse("counts:index", kwargs={"slug": "xxx"})
    two = count_queries(lambda: client_logged.get(url))

    for title in ("C", "D", "E", "F"):
        CountTypeFactory(title=title)
    six = count_queries(lambda: client_logged.get(url))

    assert six == two


def test_index_loads_the_paper_chart_theme(client_logged):
    CountTypeFactory()

    url = reverse("counts:index", kwargs={"slug": "count-type"})

    content = client_logged.get(url).content.decode()

    assert re.search(r'<script nonce="[^"]*" src="[^"]*js/chart_paper\.js">', content)


def test_index_tabs_link_their_urls_in_order(client_logged):
    CountTypeFactory(title="Xxx")

    url = reverse("counts:index", kwargs={"slug": "xxx"})
    content = client_logged.get(url).content.decode()
    tabs = re.findall(
        r'id="tab-(\w+)"[^>]*hx-get="([^"]+)"[^>]*>\s*([^<]+?)\s*</button>', content
    )

    assert tabs == [
        ("index", "/counts/c/xxx/index/", "Apžvalga"),
        ("periodicity", "/counts/c/xxx/periodicity/", "Periodiškumas"),
        ("history", "/counts/c/xxx/history/", "Istorija"),
        ("data", "/counts/c/xxx/data/", "Duomenys"),
    ]


@pytest.mark.parametrize(
    "url_name, open_tab",
    [
        pytest.param("counts:tab_index", "index", id="index"),
        pytest.param("counts:tab_periodicity", "periodicity", id="periodicity"),
        pytest.param("counts:tab_history", "history", id="history"),
        pytest.param("counts:tab_data", "data", id="data"),
    ],
)
def test_nav_marks_the_open_tab(client_logged, url_name, open_tab):
    CountTypeFactory(title="Xxx")

    url = reverse(url_name, kwargs={"slug": "xxx"})
    content = client_logged.get(url).content.decode()

    assert content.count('role="tab"') == len(TABS)
    assert content.count('aria-selected="true"') == 1
    assert f'id="tab-{open_tab}"' in content
    assert re.search(rf'id="tab-{open_tab}"[^>]+aria-selected="true"', content)


def test_nav_tabs_push_their_url(client_logged):
    CountTypeFactory(title="Xxx")

    url = reverse("counts:index", kwargs={"slug": "xxx"})
    content = client_logged.get(url).content.decode()

    assert content.count('hx-push-url="true"') == len(TABS)


def test_the_page_names_the_counter_in_the_quick_add_bar_alone(client_logged):
    CountTypeFactory(title="Xxx")

    url = reverse("counts:index", kwargs={"slug": "xxx"})
    content = client_logged.get(url).content.decode()

    assert (
        "counts-title" in content,
        _menu_button(content).count("Xxx"),
    ) == (
        False,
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

    url = reverse("counts:tab_history", kwargs={"slug": "xxx"})
    content = client_logged.get(url, headers=headers).content.decode()

    assert (
        bool(re.search(element("div", "quick-add"), content)),
        bool(re.search(element("nav", "subnav"), content)),
    ) == (whole, whole)


def test_tab_index_leaves_the_pooled_charts_to_periodicity(client_logged):
    CountFactory()

    url = reverse("counts:tab_index", kwargs={"slug": "count-type"})
    content = client_logged.get(url).content.decode()

    assert '<div id="chart-weekdays-container">' not in content
    assert '<div id="chart-months-container">' not in content
    assert '<div id="chart-histogram-container">' not in content


@time_machine.travel(datetime(1999, 7, 18))
def test_index_draws_the_overview_cards(client_logged):
    CountFactory(date=date(1999, 7, 8), quantity=3)

    url = reverse("counts:index", kwargs={"slug": "count-type"})
    content = client_logged.get(url).content.decode("utf-8")

    assert (
        [label for label, *_ in stat_cards(content)],
        bool(re.search(hook("info-row"), content)),
    ) == (["Šiais metais", "Iš viso", "Tarpas"], False)


@time_machine.travel(datetime(1999, 7, 18))
def test_index_cards_read_the_selected_year_not_the_running_one(
    client_logged, main_user
):
    main_user.year = 1998
    main_user.save()
    CountFactory(date=date(1998, 5, 1), quantity=2)
    CountFactory(date=date(1999, 7, 8), quantity=3)

    url = reverse("counts:index", kwargs={"slug": "count-type"})
    content = client_logged.get(url).content.decode("utf-8")

    assert [card[:2] for card in stat_cards(content)][:1] == [("Šiais metais", "2")]


@time_machine.travel(datetime(1999, 1, 1))
def test_index_draws_the_calendar(client_logged):
    CountFactory()

    url = reverse("counts:index", kwargs={"slug": "count-type"})
    content = client_logged.get(url).content.decode()

    assert re.search(rf'{element("div", "heat-card")}[^>]* id="heat-card">', content)


def _calendar(client_logged):
    url = reverse("counts:index", kwargs={"slug": "count-type"})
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
    CountFactory(date=date(1998, 1, 1), quantity=1)
    CountFactory(date=date(1999, 1, 2), quantity=1)

    day = _calendar_day(_calendar(client_logged), "1999-01-02")

    assert day[1] == "1999-01-02, Kiekis: 1.0, Tarpas: 366d."


@time_machine.travel(datetime(1999, 1, 10))
def test_index_calendar_draws_presence_at_one_level(client_logged):
    CountFactory(date=date(1999, 1, 2), quantity=99)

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
    CountFactory(date=date(year, 1, 2))
    CountFactory(date=date(year, 3, 4))

    url = reverse("counts:index", kwargs={"slug": "count-type"})
    with time_machine.travel(datetime(year, 7, 1)):
        strip = _gap_strip(client_logged.get(url).content.decode("utf-8"))

    assert strip.count("<i") == days
    assert len(re.findall(element("i", "hit"), strip)) == 2


def _gap_strip_ruler(content: str) -> str:
    return re.search(
        rf"{element('div', 'gap-strip__ruler')}.*?</div>", content, re.S
    ).group()


@time_machine.travel(datetime(1999, 7, 1))
def test_index_gap_strip_ruler_names_months_as_the_calendar_does(client_logged):
    CountFactory(date=date(1999, 1, 2))

    url = reverse("counts:index", kwargs={"slug": "count-type"})
    ruler = _gap_strip_ruler(client_logged.get(url).content.decode("utf-8"))

    assert re.findall(r">([^<>]+)</span>", ruler) == list(month_names().values())


@time_machine.travel(datetime(1999, 7, 1))
def test_index_gap_strip_wraps_every_month(client_logged):
    CountFactory(date=date(1999, 1, 2))

    url = reverse("counts:index", kwargs={"slug": "count-type"})
    strip = _gap_strip(client_logged.get(url).content.decode("utf-8"))

    assert len(re.findall(element("span", "gap-strip__month"), strip)) == 12


@time_machine.travel(datetime(1999, 7, 1))
def test_index_gap_strip_is_drawn_above_the_calendar_panel_not_in_it(client_logged):
    CountFactory(date=date(1999, 1, 2))

    url = reverse("counts:index", kwargs={"slug": "count-type"})
    content = client_logged.get(url).content.decode("utf-8")
    calendar = content.index('id="heat-card"')

    strips = [found.start() for found in re.finditer(hook("gap-strip"), content)]
    assert (
        [start < calendar for start in strips],
        "gap-strip" in content[calendar:],
    ) == ([True], False)


@pytest.mark.parametrize(
    "title",
    [
        pytest.param("Tarpai", id="gap_strip"),
        pytest.param("Kalendorius", id="calendar"),
    ],
)
@time_machine.travel(datetime(1999, 7, 1))
def test_index_panels_are_titled(client_logged, title):
    CountFactory(date=date(1999, 1, 2))

    url = reverse("counts:index", kwargs={"slug": "count-type"})
    content = client_logged.get(url).content.decode("utf-8")

    assert re.search(rf"<h2 {hook('panel__title')}>{title}</h2>", content)


@time_machine.travel(datetime(1999, 1, 10))
def test_index_calendar_empty_day_says_no_records(client_logged):
    CountFactory(date=date(1999, 1, 2))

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
    CountFactory.create_batch(records, date=day)

    url = reverse("counts:tab_data", kwargs={"slug": "count-type"})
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
    CountTypeFactory()
    for day in records:
        CountFactory(date=day)

    url = reverse(url_name, kwargs={"slug": "count-type"})
    actual = client_logged.get(url).content.decode("utf-8")

    assert re.search(
        rf"<div {hook('alert')}>\s*2000 metais įrašų nėra\.\s*</div>", actual
    )


@pytest.mark.parametrize(
    "url_name, kwargs",
    [
        pytest.param("counts:tab_data", {"slug": "count-type"}, id="data"),
        pytest.param("counts:tab_history", {"slug": "count-type"}, id="history"),
        pytest.param("counts:empty", {}, id="empty"),
    ],
)
def test_each_empty_counts_page_draws_the_paper_notice_not_the_legacy_alert(
    client_logged, url_name, kwargs
):
    CountTypeFactory()

    actual = client_logged.get(reverse(url_name, kwargs=kwargs)).content.decode()

    assert len(re.findall(rf"<div {hook('alert')}>", actual)) == 1
    assert not re.search(hook("alert-warning"), actual)


def test_history_of_a_counter_with_no_records_renders_its_empty_cards(
    client_logged, main_user
):
    main_user.year = 2000
    main_user.save()
    CountTypeFactory()

    url = reverse("counts:tab_history", kwargs={"slug": "count-type"})
    content = client_logged.get(url).content.decode("utf-8")

    assert len(re.findall(element("div", "trend-card"), content)) == 3
    assert "Įrašų nėra" in content
    assert "Trūksta duomenų." not in content


def test_history_chart_years(client_logged):
    obj = CountTypeFactory()
    CountFactory(date=date(1998, 5, 1), quantity=2)
    CountFactory(date=date(1999, 1, 1), quantity=1)
    CountFactory(date=date(1999, 3, 1), quantity=3)

    url = reverse("counts:tab_history", kwargs={"slug": obj.slug})
    response = client_logged.get(url)

    content = response.content.decode("utf-8")

    assert '<div id="chart-years-container">' in content
    assert (
        '<script id="chart-years-data" type="application/json">'
        '{"data": [2.0, 4.0], "categories": [1998, 1999]}</script>'
    ) in content


def test_history_panel_is_titled_by_the_years_it_spans(client_logged):
    CountFactory(date=date(1997, 1, 1))
    CountFactory(date=date(1999, 1, 1))

    url = reverse("counts:tab_history", kwargs={"slug": "count-type"})
    content = client_logged.get(url).content.decode("utf-8")

    assert re.findall(
        rf"<h2 {hook('panel__title')}>([^<]*)</h2>\s*"
        rf"<p {hook('panel__subtitle')}>([^<]*)</p>",
        content,
    ) == [("Metai", "1997–1999")]


def test_count_type_new_form_fields(client_logged):
    url = reverse("counts:type_new")
    response = client_logged.get(url)
    actual = response.content.decode()

    assert actual.count("<input") == 3
    assert actual.count("<button") == 4
    assert '<input type="text" name="title"' in actual


def test_count_type_new_valid_data(client_logged):
    data = {"title": "XXX"}
    url = reverse("counts:type_new")
    client_logged.post(url, data, follow=True)

    actual = CountType.objects.first()
    assert actual.title == "XXX"


def test_count_type_update(client_logged):
    obj = CountFactory()

    data = {"title": "YYY"}
    url = reverse("counts:type_update", kwargs={"pk": obj.pk})
    client_logged.post(url, data, follow=True)

    assert CountType.objects.count() == 1
    assert CountType.objects.first().title == "YYY"


def _type_new():
    return reverse("counts:type_new"), {"title": "XXX"}


def _type_update():
    count_type = CountTypeFactory(title="Kava")
    return reverse("counts:type_update", kwargs={"pk": count_type.pk}), {"title": "YYY"}


def _type_delete():
    count_type = CountTypeFactory(title="Kava")
    return reverse("counts:type_delete", kwargs={"pk": count_type.pk}), {
        "confirm": "Kava"
    }


# a deleted counter's slug: its index then lands on the first counter left
@pytest.mark.parametrize(
    "act, slug",
    [
        pytest.param(_type_new, "xxx", id="new"),
        pytest.param(_type_update, "yyy", id="update"),
        pytest.param(_type_delete, "kava", id="delete"),
    ],
)
def test_a_counter_form_redirects_htmx_to_its_index(client_logged, act, slug):
    url, data = act()

    response = client_logged.post(url, data, headers={"HX-Request": "true"})

    assert response.headers["HX-Redirect"] == reverse(
        "counts:index", kwargs={"slug": slug}
    )


def test_a_confirmed_counter_delete_reads_its_counter_once(client_logged):
    url, data = _type_delete()

    reads = count_queries(
        lambda: client_logged.post(url, data, headers={"HX-Request": "true"}),
        starting_with="SELECT",
        containing='FROM "counts_counttype"',
    )

    assert reads == 1


def test_count_type_delete_names_the_records_it_takes_and_the_title_to_type(
    client_logged,
):
    obj = CountTypeFactory(title="Kava")
    CountFactory(count_type=obj, date=date(1974, 1, 1))
    CountFactory(count_type=obj, date=date(1999, 1, 1))

    url = reverse("counts:type_delete", kwargs={"pk": obj.pk})
    actual = client_logged.get(url).content.decode("utf-8")

    assert re.search(
        r"</p>\s*<p>Ištrynus Kava bus ištrinta ir 2 įrašų, sukurtų nuo 1974\.</p>"
        r"\s*<label",
        actual,
    )


def test_count_type_delete_of_an_empty_counter_warns_about_nothing(client_logged):
    obj = CountTypeFactory(title="Kava")

    url = reverse("counts:type_delete", kwargs={"pk": obj.pk})
    actual = client_logged.get(url).content.decode("utf-8")

    assert re.search(r"<strong>Kava</strong>\?\s*</p>\s*<label", actual)


def test_count_type_delete_form_asks_for_the_typed_title(client_logged):
    obj = CountTypeFactory(title="Kava")

    url = reverse("counts:type_delete", kwargs={"pk": obj.pk})
    actual = client_logged.get(url).content.decode("utf-8")

    assert 'name="confirm"' in actual
    assert (
        '<label for="delete-confirm">Įrašykite skaitiklio pavadinimą</label>' in actual
    )
    assert ":disabled=\"typed !== 'Kava'\"" in actual


@pytest.mark.parametrize(
    "data",
    [pytest.param({}, id="no_title"), pytest.param({"confirm": "Not It"}, id="wrong")],
)
def test_count_type_delete_without_its_title_deletes_nothing(client_logged, data):
    _type = CountTypeFactory()
    CountFactory(count_type=_type)

    url = reverse("counts:type_delete", kwargs={"pk": _type.pk})
    client_logged.post(url, data)

    assert (CountType.objects.count(), Count.objects.count()) == (1, 1)


def test_count_type_delete(client_logged):
    _type = CountTypeFactory()
    CountFactory(count_type=_type)

    url = reverse("counts:type_delete", kwargs={"pk": _type.pk})

    client_logged.post(url, {"confirm": _type.title})

    assert CountType.objects.count() == 0
    assert Count.objects.count() == 0


def test_a_record_delete_asks_for_no_typed_title(client_logged):
    obj = CountFactory()

    url = reverse("counts:delete", kwargs={"pk": obj.pk})
    actual = client_logged.get(url).content.decode("utf-8")

    assert 'name="confirm"' not in actual
    assert "x-data" not in actual


def test_empty_says_the_user_has_no_counters(client_logged):
    url = reverse("counts:empty")
    response = client_logged.get(url)

    actual = response.content.decode("utf-8")
    assert "Jūs neturite skaitiklių." in actual


def test_count_type_delete_confirm_field_is_marked_as_dangerous(client_logged):
    obj = CountTypeFactory()

    url = reverse("counts:type_delete", kwargs={"pk": obj.pk})
    actual = client_logged.get(url).content.decode("utf-8")

    assert re.search(
        rf'{element("input", "input-danger")}[^>]*\bname="confirm"', actual
    )


def test_a_count_row_opens_its_update_form(client_logged):
    obj = CountFactory()

    content = client_logged.get(
        reverse("counts:tab_data", kwargs={"slug": obj.count_type.slug})
    ).content.decode("utf-8")

    update = reverse("counts:update", kwargs={"pk": obj.pk})
    assert edit_row_opening(update) in content


def test_data_draws_its_table_shell(client_logged):
    CountFactory()
    url = reverse("counts:tab_data", kwargs={"slug": "count-type"})

    actual = client_logged.get(url).content.decode("utf-8")

    assert re.search(
        element("table", "main", "striped", "hover", "sticky-table"), actual
    )
