import json
import re

import pytest
from django.conf import settings
from django.urls import reverse

from ....core.tests.utils import element, hooks_of
from ....expenses.tests.factories import ExpenseTypeFactory
from ....journals.tests.factories import JournalFactory
from ...models import User
from ..factories import UserFactory
from .utils import delete_url

pytestmark = pytest.mark.django_db


def test_index_renders_its_three_sections(client_logged):
    url = reverse("users:settings_index")
    response = client_logged.get(url)
    content = response.content.decode("utf-8")

    assert f'hx-post="{reverse("users:settings_journal")}"' in content
    assert f'hx-post="{reverse("users:settings_unnecessary")}"' in content
    assert "Nėra papildomų vartotojų." in content


@pytest.mark.parametrize(
    "markup",
    [
        lambda: (
            rf'<div hx-get="{reverse("users:settings_users")}"'
            r' hx-trigger="delete_user from:body">'
        ),
        lambda: (
            rf'{element("button", "js-invite")}[^>]*\shx-get="{reverse("users:invite")}"'
            r' hx-target="#mainModal">Siųsti pakvietimo nuorodą</button>'
        ),
    ],
    ids=["users_reload_on_delete", "invite_opens_in_the_modal"],
)
def test_index_wires_its_users_section(client_logged, markup):
    content = client_logged.get(reverse("users:settings_index")).content.decode()

    assert len(re.findall(markup(), content)) == 1


USER_ROW = re.compile(
    r"<tr>\s*<td[^>]*>([^<]*)</td>\s*<td[^>]*>([^<]*)</td>\s*"
    r'<td[^>]*><i class="([^"]*)"></i></td>\s*'
    rf"{element('td', 'delete-col')}[^>]*>\s*"
    r'<a role="button" hx-get="([^"]*)" hx-target="#mainModal" title="([^"]*)">'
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

    content = client_logged.get(reverse("users:settings_users")).content.decode()
    actual = [
        (name, email, hooks_of(mark, "superuser-yes", "superuser-no"), (url, label))
        for name, email, mark, url, label in USER_ROW.findall(content)
    ]

    assert re.findall(r"<th\b[^>]*>([^<]*)</th>", content) == [
        "Vartotojas",
        "El. paštas",
        "Administratorius",
        "",
    ]
    assert sorted(actual) == [
        ("ana", "ana@ana.lt", ("superuser-yes",), (delete_url(ana), "Trinti")),
        ("ben", "ben@ben.lt", ("superuser-no",), (delete_url(ben), "Trinti")),
    ]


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
    ) == ({main_user.pk, kept.pk}, {"delete_user": {}})


def test_unnecessary_page_renders_its_form(client_logged):
    url = reverse("users:settings_unnecessary")
    response = client_logged.get(url)
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert f'hx-post="{url}"' in content
    assert 'name="savings"' in content


@pytest.mark.parametrize(
    "data, saved, answer, seed_lang, url_name",
    [
        pytest.param(
            lambda types: {"savings": True, "choices": [kind.pk for kind in types]},
            lambda types: ("Mine", "en", True, f"[{types[0].pk}, {types[1].pk}]"),
            lambda: (302, reverse("users:settings_unnecessary"), "", {}),
            "en",
            "users:settings_unnecessary",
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
            "users:settings_journal",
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
            "users:settings_journal",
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


def test_journal_settings_status_code(client_logged):
    url = reverse("users:settings_journal")
    response = client_logged.get(url)
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert f'hx-post="{url}"' in content
    assert 'name="title"' in content
    assert 'name="lang"' in content
