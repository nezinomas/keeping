import json
import re

import pytest
from django.conf import settings
from django.urls import reverse

from ....core.tests.utils import (
    ATTRIBUTE,
    CONTROL,
    OPEN_TAB,
    PAGE_TITLE,
    PAPER_PARTS,
    PAPER_TABLE_HOOKS,
    ROW_ACT,
    element,
    field_errors,
    hook,
    hooks_of,
    nav_tabs,
    page_headings,
    paper_page_parts,
    quick_add_pills,
    tab_fragment,
    table_shells,
    too_short,
)
from ....expenses.tests.factories import ExpenseTypeFactory
from ....journals.tests.factories import JournalFactory
from ...models import User
from ..factories import UserFactory
from .utils import delete_url

pytestmark = pytest.mark.django_db


SETTINGS_TABS = [
    ("journal", "/settings/journal/", "Svetainės nustatymai"),
    ("users", "/settings/users/", "Vartotojai"),
    ("unnecessary", "/settings/unnecessary/", "Nebūtinos išlaidos"),
]
WHOLE_PAGE = {
    "parts": dict.fromkeys(PAPER_PARTS, True) | {"sticky headers": False},
    "headings": [(("visually-hidden",), "Nustatymai")],
    "tabs": SETTINGS_TABS,
}
# (url, event) of the listener that loads the open Tab again
TAB_RELOAD = re.compile(
    r'<div hx-get="([^"]*)"[^>]*\shx-trigger="(\w+) from:body"[^>]*\sid="tab-reload"'
)
FRAGMENT = {"parts": dict.fromkeys(PAPER_PARTS, False), "headings": [], "tabs": []}


@pytest.mark.parametrize(
    "path, headers, title, drawn, open_tab, reload",
    [
        pytest.param(
            "/settings/",
            {},
            "Svetainės nustatymai",
            WHOLE_PAGE,
            ["journal"],
            ("/settings/journal/", "reloadJournal"),
            id="index",
        ),
        pytest.param(
            "/settings/journal/",
            {},
            "Svetainės nustatymai",
            WHOLE_PAGE,
            ["journal"],
            ("/settings/journal/", "reloadJournal"),
            id="journal",
        ),
        pytest.param(
            "/settings/users/",
            {},
            "Vartotojai",
            WHOLE_PAGE,
            ["users"],
            ("/settings/users/", "reload"),
            id="users",
        ),
        pytest.param(
            "/settings/unnecessary/",
            {},
            "Nebūtinos išlaidos",
            WHOLE_PAGE,
            ["unnecessary"],
            ("/settings/unnecessary/", "reloadUnnecessary"),
            id="unnecessary",
        ),
        pytest.param(
            "/settings/users/",
            {"HX-Request": "true"},
            "Vartotojai",
            FRAGMENT,
            [],
            ("/settings/users/", "reload"),
            id="fragment",
        ),
    ],
)
def test_a_settings_tab_is_the_whole_paper_page_unless_htmx_asks(
    client_logged, path, headers, title, drawn, open_tab, reload
):
    content = client_logged.get(path, headers=headers).content.decode()

    assert {
        "title": PAGE_TITLE.findall(content),
        "parts": paper_page_parts(content),
        "headings": page_headings(content),
        "tabs": nav_tabs(content),
        "open": OPEN_TAB.findall(content),
        "reload": TAB_RELOAD.findall(content),
    } == {
        "title": [f"Nustatymai | {title}"],
        **drawn,
        "open": open_tab,
        "reload": [reload],
    }


def test_the_invite_is_a_pill_of_the_users_tab(client_logged):
    content = client_logged.get("/settings/").content.decode()

    assert quick_add_pills(content) == [
        ("button", "users", 'hx-get="/invite/"', "Siųsti pakvietimo nuorodą")
    ]


# (classes, text) of each notice
NOTICE = re.compile(rf"{element('div', 'alert')} class=\"([^\"]*)\">([^<]*)</div>")


def test_the_users_tab_says_when_no_one_else_is_there(client_logged):
    UserFactory(username="cid", email="cid@cid.lt", journal=JournalFactory(title="C"))

    content = tab_fragment(client_logged, "/settings/users/")

    assert [
        (hooks_of(classes, "alert", "alert-warning"), text)
        for classes, text in NOTICE.findall(content)
    ] == [(("alert",), "Nėra papildomų vartotojų.")]


# (username, its cell's acts, email, the Admin cell's icon, its other attributes)
# of each row
USER_ROW = re.compile(
    rf"<tr>\s*<td>\s*<span {hook('lead-cell')}>\s*([^<]*?)\s*"
    r"(<button\b(?:(?!</td>)[\s\S])*)</td>\s*"
    r"<td[^>]*>([^<]*)</td>\s*"
    r'<td[^>]*>\s*(?:<i class="([^"]*)"([^>]*)></i>)?\s*</td>\s*</tr>'
)


def test_users_list_draws_a_row_per_other_user(main_user, client_logged):
    ana = UserFactory(
        username="ana", email="ana@ana.lt", is_superuser=True, journal=main_user.journal
    )
    ben = UserFactory(
        username="ben",
        email="ben@ben.lt",
        is_superuser=False,
        journal=main_user.journal,
    )
    UserFactory(username="cid", email="cid@cid.lt", journal=JournalFactory(title="C"))

    content = client_logged.get(reverse("users:tab_users")).content.decode()
    actual = [
        (
            name,
            ROW_ACT.findall(acts),
            email,
            [icon for icon in mark.split() if icon.startswith("bi-")],
            attrs.strip(),
        )
        for name, acts, email, mark, attrs in USER_ROW.findall(content)
    ]

    assert re.findall(r"<th\b[^>]*>([^<]*)</th>", content) == [
        "Vartotojas",
        "El. paštas",
        "Administratorius",
    ]
    assert sorted(actual) == [
        (
            "ana",
            [(delete_url(ana), "Trinti")],
            "ana@ana.lt",
            ["bi-check-circle"],
            'role="img" aria-label="Administratorius"',
        ),
        ("ben", [(delete_url(ben), "Trinti")], "ben@ben.lt", [], ""),
    ]


# a table's start tag, right inside the box it scrolls in on a phone
BOXED_TABLE = re.compile(
    rf"{element('div', 'table-responsive')}[^>]*>\s*(<table\b[^>]*>)"
)


def test_the_users_table_is_the_shared_one_with_no_pinned_header(
    main_user, client_logged
):
    UserFactory(username="ana", email="ana@ana.lt", journal=main_user.journal)
    shells = table_shells(*PAPER_TABLE_HOOKS)

    content = tab_fragment(client_logged, "/settings/users/")
    boxed = "".join(BOXED_TABLE.findall(content))

    assert shells(content) == shells(boxed) == [(("hover", "main", "striped"), "")]


def test_users_delete_load_form(main_user, client_logged):
    u1 = UserFactory(username="X", email="x@x.x", journal=main_user.journal)

    url = delete_url(u1)
    response = client_logged.get(url, {})
    actual = response.content.decode()

    assert response.status_code == 200
    form = r'<form\b(?=[^>]*\sid="delete-form")[^>]*\shx-post="([^"]*)"'
    assert re.findall(form, actual) == [url]
    assert "Ar tikrai norite ištrinti: <strong>X</strong>?" in actual
    title = rf"{element('h5', 'modal-title')}[^>]*>([^<]*)</h5>"
    assert re.findall(title, actual) == ["Trinti vartotoją"]


def test_users_delete(main_user, client_logged):
    u1 = UserFactory(username="X", email="x@x.x", journal=main_user.journal)
    kept = UserFactory(username="Y", email="y@x.x", journal=main_user.journal)

    response = client_logged.post(delete_url(u1), {})

    assert (
        set(User.objects.values_list("pk", flat=True)),
        json.loads(response.headers.get("HX-Trigger", "null")),
    ) == ({main_user.pk, kept.pk}, {"reload": {}})


@pytest.mark.parametrize(
    "path, controls",
    [
        pytest.param(
            "/settings/journal/",
            [("select", "", "lang"), ("input", "text", "title")],
            id="journal",
        ),
        pytest.param(
            "/settings/unnecessary/",
            [("input", "checkbox", "choices"), ("input", "checkbox", "savings")],
            id="unnecessary",
        ),
    ],
)
def test_a_settings_form_posts_into_its_tab(main_user, client_logged, path, controls):
    ExpenseTypeFactory(title="X", journal=main_user.journal)

    content = tab_fragment(client_logged, path)
    forms = [
        dict(ATTRIBUTE.findall(attrs))
        for attrs in re.findall(r"<form\b([^>]*)>", content)
    ]

    assert [
        {name: form.get(name) for name in ("hx-post", "hx-target", "hx-sync")}
        for form in forms
    ] == [
        {
            "hx-post": path,
            "hx-target": "#tab_content",
            "hx-sync": "#tab_content:drop",
        }
    ]
    assert CONTROL.findall(content) == [
        ("input", "hidden", "csrfmiddlewaretoken"),
        *controls,
    ]


def test_a_refused_save_redraws_its_tab_with_the_error(main_user, client_logged):
    journal = main_user.journal
    journal.title = "Mine"
    journal.lang = "lt"
    journal.save()

    response = client_logged.post(
        "/settings/journal/",
        {"lang": "en", "title": "xx"},
        headers={"HX-Request": "true"},
    )
    content = response.content.decode()
    journal.refresh_from_db()

    assert response.status_code == 200
    assert (PAGE_TITLE.findall(content), field_errors(content)) == (
        ["Nustatymai | Svetainės nustatymai"],
        [("title", too_short(3, 2))],
    )
    assert (journal.title, journal.lang) == ("Mine", "lt")


@pytest.mark.parametrize(
    "data, saved, answer, seed_lang, url_name",
    [
        pytest.param(
            lambda types: {"savings": True, "choices": [kind.pk for kind in types]},
            lambda types: ("Mine", "en", True, f"[{types[0].pk}, {types[1].pk}]"),
            lambda: (302, reverse("users:tab_unnecessary"), "", {}),
            "en",
            "users:tab_unnecessary",
            id="unnecessary",
        ),
        pytest.param(
            lambda types: {"lang": "lt", "title": "Theirs"},
            lambda types: ("Theirs", "lt", False, "[]"),
            lambda: (
                200,
                "",
                reverse("users:settings_index"),
                {settings.LANGUAGE_COOKIE_NAME: "lt"},
            ),
            "en",
            "users:tab_journal",
            id="journal_lt",
        ),
        pytest.param(
            lambda types: {"lang": "en", "title": "Theirs"},
            lambda types: ("Theirs", "en", False, "[]"),
            lambda: (
                200,
                "",
                reverse("users:settings_index"),
                {settings.LANGUAGE_COOKIE_NAME: "en"},
            ),
            "lt",
            "users:tab_journal",
            id="journal_en",
        ),
    ],
)
def test_a_settings_form_saves_the_journal(
    client_logged, main_user, data, saved, answer, seed_lang, url_name
):
    journal = main_user.journal
    journal.title = "Mine"
    journal.lang = seed_lang
    journal.unnecessary_savings = False
    journal.unnecessary_expenses = "[]"
    journal.save()
    types = [
        ExpenseTypeFactory(title="X", journal=journal),
        ExpenseTypeFactory(title="Y", journal=journal),
    ]

    # the mutation run counts a crash as survived: read a broken view as its status
    client_logged.raise_request_exception = False
    response = client_logged.post(reverse(url_name), data(types))
    journal.refresh_from_db()

    assert (
        journal.title,
        journal.lang,
        journal.unnecessary_savings,
        journal.unnecessary_expenses,
    ) == saved(types)
    assert (
        response.status_code,
        response.get("Location", ""),
        response.get("HX-Redirect", ""),
        {name: cookie.value for name, cookie in response.cookies.items()},
    ) == answer()
