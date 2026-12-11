import re

import pytest
from django.urls import reverse

from ....core.tests.utils import element, hooks_of
from ....expenses.tests.factories import ExpenseTypeFactory
from ....journals.models import Journal
from ....journals.tests.factories import JournalFactory
from ..factories import User, UserFactory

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


def _delete_url(user):
    return reverse("users:settings_users_delete", kwargs={"pk": user.pk})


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

    assert sorted(actual) == [
        ("ana", "ana@ana.lt", ("superuser-yes",), (_delete_url(ana), "Trinti")),
        ("ben", "ben@ben.lt", ("superuser-no",), (_delete_url(ben), "Trinti")),
    ]


def test_users_no_additional_users(client_logged):
    url = reverse("users:settings_users")
    response = client_logged.get(url)
    actual = response.content.decode("utf-8")

    assert "Nėra papildomų vartotojų." in actual


def test_users_delete_load_form(main_user, client_logged):
    u1 = UserFactory(username="X", email="x@x.x", journal=main_user.journal)

    url = reverse("users:settings_users_delete", kwargs={"pk": u1.pk})
    response = client_logged.get(url, {})
    actual = response.content.decode()

    assert response.status_code == 200
    assert f'hx-post="{url}"' in actual
    assert f"Ar tikrai norite ištrinti: <strong>{u1}</strong>?" in actual


def test_users_delete(main_user, client_logged):
    u1 = UserFactory(username="X", email="x@x.x", journal=main_user.journal)

    url = reverse("users:settings_users_delete", kwargs={"pk": u1.pk})
    client_logged.post(url, {})

    assert User.objects.all().count() == 1


def test_users_get_cant_delete_self(main_user, client_logged):
    url = reverse("users:settings_users_delete", kwargs={"pk": main_user.pk})
    response = client_logged.get(url, {})

    assert response.status_code == 404


def test_users_post_cant_delete_self(main_user, client_logged):
    url = reverse("users:settings_users_delete", kwargs={"pk": main_user.pk})
    client_logged.post(url)

    assert User.objects.all().count() == 1


def test_unnecessary_page_renders_its_form(client_logged):
    url = reverse("users:settings_unnecessary")
    response = client_logged.get(url)
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert f'hx-post="{url}"' in content
    assert 'name="savings"' in content


def test_unnecessary_form_save_checked_all(client_logged):
    e1 = ExpenseTypeFactory(title="X")
    e2 = ExpenseTypeFactory(title="Y")

    data = {"savings": True, "choices": {e1.pk, e2.pk}}
    url = reverse("users:settings_unnecessary")
    client_logged.post(url, data)

    actual = Journal.objects.first()
    assert actual.unnecessary_expenses == f"[{e1.pk}, {e2.pk}]"
    assert actual.unnecessary_savings


@pytest.mark.parametrize(
    "act",
    [
        lambda client, seed: client.post(_delete_url(seed["boss"]), follow=True),
        lambda client, seed: client.post(_delete_url(seed["cid"]), follow=True),
        lambda client, seed: client.post(
            reverse("users:settings_unnecessary"),
            {"savings": True, "choices": [seed["food"].pk]},
            follow=True,
        ),
        lambda client, seed: client.post(
            reverse("users:settings_journal"),
            {"lang": "en", "title": "Theirs"},
            follow=True,
        ),
    ],
    ids=[
        "delete_the_superuser",
        "delete_a_member",
        "unnecessary",
        "journal",
    ],
)
def test_a_member_post_to_settings_is_refused(main_user, client_logged, act):
    journal = main_user.journal
    journal.title = "Mine"
    journal.lang = "lt"
    journal.unnecessary_savings = False
    journal.unnecessary_expenses = "[]"
    journal.save()
    main_user.is_superuser = False
    main_user.save()
    seed = {
        "boss": UserFactory(
            username="boss", email="boss@b.lt", is_superuser=True, journal=journal
        ),
        "cid": UserFactory(
            username="cid", email="cid@c.lt", is_superuser=False, journal=journal
        ),
        "food": ExpenseTypeFactory(title="Food", journal=journal),
    }

    response = act(client_logged, seed)
    journal.refresh_from_db()
    actual = (
        response.redirect_chain,
        set(User.objects.filter(journal=journal)),
        (
            journal.title,
            journal.lang,
            journal.unnecessary_savings,
            journal.unnecessary_expenses,
        ),
    )

    assert actual == (
        [("/", 302)],
        {main_user, seed["boss"], seed["cid"]},
        ("Mine", "lt", False, "[]"),
    )


def test_journal_settings_status_code(client_logged):
    url = reverse("users:settings_journal")
    response = client_logged.get(url)
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert f'hx-post="{url}"' in content
    assert 'name="title"' in content
    assert 'name="lang"' in content


def test_journal_settings_form_save(client_logged):
    data = {"lang": "lt", "title": "xxx"}

    url = reverse("users:settings_journal")
    client_logged.post(url, data)

    actual = Journal.objects.first()
    assert actual.lang == "lt"
    assert actual.title == "xxx"
