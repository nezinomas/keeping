import re
from datetime import timedelta
from types import SimpleNamespace

import pytest
import time_machine
from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.signing import TimestampSigner
from django.test import Client, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from ....core.tests.utils import CSRF, element
from ....expenses.tests.factories import ExpenseTypeFactory
from ....journals.models import Journal
from ....users.models import User
from ....users.tests.factories import UserFactory
from .utils import delete_url

pytestmark = pytest.mark.django_db


def test_successful_login(client):
    url = reverse("users:login")
    credentials = {"username": "bob", "password": "123"}

    response = client.post(url, credentials, follow=True)

    assert response.status_code == 200
    assert response.redirect_chain == [("/", 302)]
    assert response.context["user"].is_authenticated
    assert response.context["user"].journal.title == "bob Journal"


@pytest.mark.no_main_user
@time_machine.travel("2000-12-15")
def test_user_year_month_values_fill_on_login_if_empty(client):
    UserFactory(year=None, month=None)

    url = reverse("users:login")
    credentials = {"username": "bob", "password": "123"}

    response = client.post(url, credentials, follow=True)

    assert response.status_code == 200
    assert response.context["user"].is_authenticated

    assert response.context["user"].year == 2000
    assert response.context["user"].month == 12


@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize(
    "visit, link, present",
    [
        (
            lambda client: client.post(
                reverse("users:login"), {"username": "xxx", "password": "xxx"}
            ),
            "users:password_reset",
            True,
        ),
        (
            lambda client: client.get(reverse("users:login")),
            "users:password_reset",
            False,
        ),
        (lambda client: client.get(reverse("users:login")), "users:signup", True),
        (lambda client: client.get(reverse("users:signup")), "users:signup", False),
        (lambda client: client.get(reverse("users:signup")), "users:login", True),
    ],
    ids=[
        "login_errors_reset",
        "login_no_reset",
        "login_signup",
        "signup_no_signup",
        "signup_login",
    ],
)
def test_page_links(client, visit, link, present):
    response = visit(client)
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert (f'href="{reverse(link)}"' in content) is present


@pytest.mark.parametrize(
    "act, status, hops, logged_in",
    [
        pytest.param(
            lambda client, url: client.get(url, follow=True),
            405,
            [],
            True,
            id="get",
        ),
        pytest.param(
            lambda client, url: client.post(url, follow=True),
            200,
            ["users:login"],
            False,
            id="post",
        ),
        pytest.param(
            lambda client, url: client.post(
                url, {"next": "https://example.com/"}, follow=True
            ),
            200,
            ["users:login"],
            False,
            id="post_next_to_another_host",
        ),
        pytest.param(
            lambda client, url: client.post(
                url, {"next": reverse("users:signup")}, follow=True
            ),
            200,
            ["users:signup"],
            False,
            id="post_next_on_this_host",
        ),
    ],
)
@override_settings(ENV={"CAN_SIGN_UP": True})
def test_only_a_logout_post_ends_the_session(
    client_logged, act, status, hops, logged_in
):
    url = reverse("users:logout")

    response = act(client_logged, url)

    assert response.status_code == status
    assert response.redirect_chain == [(reverse(hop), 302) for hop in hops]
    assert (SESSION_KEY in client_logged.session) is logged_in


@pytest.mark.parametrize(
    "data",
    [
        pytest.param({}, id="missing"),
        pytest.param({"csrfmiddlewaretoken": "b" * 32}, id="mismatched"),
    ],
)
def test_a_logout_post_without_a_valid_csrf_token_is_refused(main_user, data):
    client = Client(enforce_csrf_checks=True)
    client.force_login(main_user)
    client.cookies[settings.CSRF_COOKIE_NAME] = "a" * 32

    response = client.post(reverse("users:logout"), data)

    assert response.status_code == 403
    assert SESSION_KEY in client.session


@pytest.mark.parametrize(
    "url_name",
    ["users:logout", "users:password_change", "users:invite", "users:settings_index"],
    ids=["logout", "password_change", "invite", "settings_index"],
)
def test_anonymous_user_is_sent_to_login(client, url_name):
    response = client.get(reverse(url_name), follow=True)

    assert response.status_code == 200
    assert response.resolver_match.url_name == "login"


@pytest.mark.parametrize(
    "headers, redirect_chain, hx_redirect",
    [
        pytest.param({}, [("/", 302)], None, id="page"),
        pytest.param({"HX-Request": "true"}, [], "/", id="htmx"),
    ],
)
@pytest.mark.parametrize(
    "act",
    [
        pytest.param(
            lambda client, seed, headers: client.get(
                reverse("users:invite"), headers=headers, follow=True
            ),
            id="invite_form",
        ),
        pytest.param(
            lambda client, seed, headers: client.post(
                reverse("users:invite"),
                {"email": "dan@d.lt"},
                headers=headers,
                follow=True,
            ),
            id="invite",
        ),
        pytest.param(
            lambda client, seed, headers: client.get(
                reverse("users:settings_index"), headers=headers, follow=True
            ),
            id="settings_index",
        ),
        pytest.param(
            lambda client, seed, headers: client.get(
                reverse("users:settings_users"), headers=headers, follow=True
            ),
            id="settings_users",
        ),
        pytest.param(
            lambda client, seed, headers: client.get(
                delete_url(seed.cid), headers=headers, follow=True
            ),
            id="settings_users_delete",
        ),
        pytest.param(
            lambda client, seed, headers: client.get(
                reverse("users:settings_unnecessary"), headers=headers, follow=True
            ),
            id="settings_unnecessary",
        ),
        pytest.param(
            lambda client, seed, headers: client.get(
                reverse("users:settings_journal"), headers=headers, follow=True
            ),
            id="settings_journal",
        ),
        pytest.param(
            lambda client, seed, headers: client.post(
                delete_url(seed.boss), headers=headers, follow=True
            ),
            id="delete_the_superuser",
        ),
        pytest.param(
            lambda client, seed, headers: client.post(
                delete_url(seed.cid), headers=headers, follow=True
            ),
            id="delete_a_member",
        ),
        pytest.param(
            lambda client, seed, headers: client.post(
                reverse("users:settings_unnecessary"),
                {"savings": True, "choices": [seed.food.pk]},
                headers=headers,
                follow=True,
            ),
            id="unnecessary",
        ),
        pytest.param(
            lambda client, seed, headers: client.post(
                reverse("users:settings_journal"),
                {"lang": "en", "title": "Theirs"},
                headers=headers,
                follow=True,
            ),
            id="journal",
        ),
    ],
)
def test_a_member_is_turned_back_to_the_overview(
    main_user, client_logged, act, headers, redirect_chain, hx_redirect
):
    journal = main_user.journal
    journal.title = "Mine"
    journal.lang = "lt"
    journal.unnecessary_savings = False
    journal.unnecessary_expenses = "[]"
    journal.save()
    main_user.is_superuser = False
    main_user.save()
    seed = SimpleNamespace(
        boss=UserFactory(
            username="boss", email="boss@b.lt", is_superuser=True, journal=journal
        ),
        cid=UserFactory(
            username="cid", email="cid@c.lt", is_superuser=False, journal=journal
        ),
        food=ExpenseTypeFactory(title="Food", journal=journal),
    )

    response = act(client_logged, seed, headers)
    journal.refresh_from_db()
    actual = (
        response.status_code,
        response.redirect_chain,
        response.get("HX-Redirect"),
        set(User.objects.filter(journal=journal)),
        (
            journal.title,
            journal.lang,
            journal.unnecessary_savings,
            journal.unnecessary_expenses,
        ),
        mail.outbox,
    )

    assert actual == (
        200,
        redirect_chain,
        hx_redirect,
        {main_user, seed.boss, seed.cid},
        ("Mine", "lt", False, "[]"),
        [],
    )


@override_settings(ENV={"CAN_SIGN_UP": False})
def test_signup_redirects_to_login(client):
    url = reverse("users:signup")
    response = client.get(url, follow=True)

    assert response.resolver_match.view_name == "users:login"


REQUIRED = "Šis laukas yra privalomas."

SIGNUP = {
    "username": "john",
    "email": "john@dot.com",
    "password1": "abcdef123456",
    "password2": "abcdef123456",
}


@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.no_main_user
def test_signup_user_authentication(client):
    client.post(reverse("users:signup"), SIGNUP)

    url = reverse("bookkeeping:tab_overview")
    response = client.get(url)
    user = response.context["user"]

    assert user.is_authenticated


@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize(
    "url_name, client_of, saved_nothing, fields",
    [
        pytest.param(
            "users:signup",
            lambda request: request.getfixturevalue("client"),
            lambda: (User.objects.exists(), Journal.objects.exists()) == (False, False),
            ["username", "email", "password1", "password2"],
            marks=pytest.mark.no_main_user,
            id="signup",
        ),
        pytest.param(
            "users:password_change",
            lambda request: request.getfixturevalue("client_logged"),
            lambda: User.objects.get().check_password("123"),
            ["old_password", "new_password1", "new_password2"],
            id="password_change",
        ),
    ],
)
def test_an_empty_form_is_refused_naming_each_field_required(
    request, url_name, client_of, saved_nothing, fields
):
    response = client_of(request).post(reverse(url_name), {})
    errors = re.findall(
        r'<input\b[^>]*\sname="(\w+)"[^>]*>\s*'
        + element("div", "invalid-feedback")
        + r"[^>]*>([^<]*)</div>",
        response.content.decode(),
    )

    assert errors == [(field, REQUIRED) for field in fields]
    assert saved_nothing()


@pytest.mark.parametrize(
    "email_of, recipients",
    [(lambda user: user.email, [["known@x.lt"]]), (lambda user: "xxx@xxx.yy", [])],
    ids=["known_email", "unknown_email"],
)
def test_password_reset_lands_on_done_mailing_only_a_known_address(
    client, email_of, recipients
):
    user = UserFactory(username="known", email="known@x.lt")
    url = reverse("users:password_reset")
    response = client.post(url, {"email": email_of(user)}, follow=True)

    assert response.status_code == 200
    assert response.resolver_match.url_name == "password_reset_done"
    assert [sent.to for sent in mail.outbox] == recipients


def test_password_reset_email_subject(client):
    user = UserFactory()
    url = reverse("users:password_reset")
    client.post(url, {"email": user.email})
    email = mail.outbox[0].subject

    assert email == "Please reset your password"


@time_machine.travel("2020-01-01 12:00:00", tick=False)
def test_password_reset_email_body(client):
    user = UserFactory(username="forgetful", email="forgetful@x.lt")
    client.post(reverse("users:password_reset"), {"email": "forgetful@x.lt"})
    email = mail.outbox[0].body

    assert f"\nhttp://testserver{_confirm_url_of(user)}\n" in email
    assert "In case you forgot your username: forgetful\n" in email
    assert "for the email address forgetful@x.lt.\n" in email


@pytest.mark.parametrize(
    "url_name",
    ["users:password_reset_done", "users:password_reset_complete"],
    ids=["reset_done", "reset_complete"],
)
def test_reset_pages_link_back_to_login(client, url_name):
    content = client.get(reverse(url_name)).content.decode("utf-8")

    login = _link("users:login", "Grįžti į prisijungimo puslapį")
    assert len(re.findall(login, content)) == 1


def _confirm_url_of(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)

    return reverse(
        "users:password_reset_confirm", kwargs={"uidb64": uid, "token": token}
    )


@pytest.fixture
def _invalid_confirm_response(client):
    user = UserFactory()
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)

    # invalidate the token by changing the password
    user.set_password("xxx")
    user.save()

    url = reverse(
        "users:password_reset_confirm", kwargs={"uidb64": uid, "token": token}
    )
    return client.get(url, follow=True)


def test_password_reset_confirm_invalid_html(_invalid_confirm_response):
    response = _invalid_confirm_response
    url = reverse("users:password_reset")
    content = response.content.decode("utf-8")

    assert f'href="{url}"' in content
    assert "Prašyti naujos slaptažodžio atstatymo nuorodos" in content


def _link(url_name, label):
    return rf'<a href="{re.escape(reverse(url_name))}">{re.escape(label)}</a>'


def _alert_success(text):
    return rf"{element('div', 'alert-success')}[^>]*>\s*{text}\s*</div>"


def _card_text(text):
    return rf"<p>{re.escape(text)}</p>"


@pytest.mark.parametrize(
    "url, markup",
    [
        pytest.param(
            lambda: reverse("users:password_change_done"),
            lambda: _alert_success(r"<strong>Sėkmė!</strong> Slaptažodis pakeistas!"),
            id="change_done_alert",
        ),
        pytest.param(
            lambda: reverse("users:password_change_done"),
            lambda: _link("bookkeeping:tab_overview", "Grįžti į pagrindinį puslapį"),
            id="change_done_home_link",
        ),
        pytest.param(
            lambda: reverse("users:password_reset_complete"),
            lambda: r"<h3>Slaptažodis pakeistas!</h3>",
            id="reset_complete_heading",
        ),
        pytest.param(
            lambda: reverse("users:password_reset_complete"),
            lambda: _alert_success(
                re.escape("Sėkmingai pakeitėte slaptažodį! Dabar galite prisijungti.")
            ),
            id="reset_complete_alert",
        ),
        pytest.param(
            lambda: reverse("users:password_reset_complete"),
            lambda: _link("users:login", "Grįžti į prisijungimo puslapį"),
            id="reset_complete_login_link",
        ),
        pytest.param(
            lambda: _confirm_url_of(UserFactory(username="ana", email="ana@ana.lt")),
            lambda: r"<h3>Keisti <b>ana</b> slaptažodį </h3>",
            id="reset_confirm_heading",
        ),
        pytest.param(
            lambda: reverse("users:password_reset"),
            lambda: _card_text(
                "Įveskite savo el. pašto adresą ir sistema atsiųs nuorodą, kad "
                "atstatytumėte slaptažodį."
            ),
            id="reset_card_text",
        ),
        pytest.param(
            lambda: reverse("users:password_reset_done"),
            lambda: _card_text(
                "Patikrinkite el. pašto dėžutę, joje turi būti laiškas su "
                "slaptažodžio atstatymo nuoroda. Jei laiško negausite per kelias "
                "minutes, patikrinkite šlamšto aplanką."
            ),
            id="reset_done_card_text",
        ),
    ],
)
def test_a_password_page_draws_its_text(client_logged, url, markup):
    content = client_logged.get(url(), follow=True).content.decode("utf-8")

    assert len(re.findall(markup(), content)) == 1


@pytest.mark.parametrize(
    "url_name, markup, count",
    [
        pytest.param(
            "users:invite",
            lambda: (
                rf'<form\b[^>]*\sid="invite-form"[^>]*\shx-post="{reverse("users:invite")}"'
            ),
            1,
            id="posts_to_itself",
        ),
        pytest.param(
            "users:invite",
            lambda: rf"{element('h5', 'modal-title')}[^>]*>Pakvietimas</h5>",
            1,
            id="title",
        ),
        pytest.param(
            "users:invite",
            lambda: (
                rf"{element('button', 'button-close', 'modal-close')}"
                r'[^>]*\saria-label="Uždaryti"></button>'
            ),
            1,
            id="close_mark",
        ),
        pytest.param(
            "users:invite",
            lambda: (
                rf"{element('button', 'button-active', 'modal-close')}"
                r"[^>]*>\s*Uždaryti\s*</button>"
            ),
            1,
            id="close_button",
        ),
        pytest.param(
            "users:invite_done",
            lambda: (
                rf"{element('div', 'modal-body')}[^>]*>\s*"
                r"<p>Laiškas išsiųstas</p>\s*</div>"
            ),
            1,
            id="done_says_the_email_was_sent",
        ),
        pytest.param(
            "users:invite",
            lambda: (
                r'<button\b[^>]*\stype="submit"[^>]*\sid="submit"[^>]*>'
                r"\s*Siųsti pakvietimą\s*</button>"
            ),
            1,
            id="draws_its_submit",
        ),
        pytest.param(
            "users:invite_done",
            lambda: r'id="submit"',
            0,
            id="done_draws_no_submit",
        ),
    ],
)
def test_invite_modal_draws_its_parts(client_logged, url_name, markup, count):
    content = client_logged.get(reverse(url_name)).content.decode("utf-8")

    assert len(re.findall(markup(), content)) == count


NEXT = 'type="hidden" name="next"'


@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize(
    "url, counts",
    [
        (
            lambda: reverse("users:signup"),
            {
                "<input": 6,
                CSRF: 1,
                NEXT: 1,
                'type="text"': 1,
                'type="email"': 1,
                'type="password"': 2,
            },
        ),
        (
            lambda: reverse("users:password_reset"),
            {"<input": 3, CSRF: 1, NEXT: 1, 'type="email"': 1},
        ),
        (
            lambda: _confirm_url_of(UserFactory()),
            {"<input": 4, CSRF: 1, 'type="password"': 2},
        ),
        (
            lambda: reverse("users:password_change"),
            {"<input": 5, CSRF: 1, 'type="password"': 3},
        ),
        (
            lambda: reverse("users:invite"),
            {"<input": 2, CSRF: 1, 'type="email"': 1},
        ),
    ],
    ids=[
        "signup",
        "password_reset",
        "password_reset_confirm",
        "password_change",
        "invite",
    ],
)
def test_form_inputs(client_logged, url, counts):
    form = client_logged.get(url(), follow=True).content.decode("utf-8")

    assert {markup: form.count(markup) for markup in counts} == counts


@pytest.fixture
def _change_valid_data():
    return {
        "old_password": "123",
        "new_password1": "new_password",
        "new_password2": "new_password",
    }


def test_password_change_changes_the_password_and_keeps_the_login(
    client_logged, main_user, _change_valid_data
):
    url = reverse("users:password_change")
    response = client_logged.post(url, _change_valid_data, follow=True)

    main_user.refresh_from_db()
    index = client_logged.get(reverse("bookkeeping:tab_overview"))

    assert response.resolver_match.url_name == "password_change_done"
    assert main_user.check_password("new_password")
    assert index.context["user"].is_authenticated


@pytest.mark.parametrize("is_superuser", [True, False], ids=["super", "ordinary"])
def test_invite_link_on_settings_page(main_user, client_logged, is_superuser):
    main_user.is_superuser = is_superuser
    main_user.save()

    response = client_logged.get(reverse("users:settings_index"), follow=True)
    content = response.content.decode("utf-8")

    # the button that opens the invite form, the superuser's alone: an ordinary user's
    # page holds its url nowhere
    url = reverse("users:invite")
    invites = re.findall(
        rf'<button\b[^>]*\shx-get="{re.escape(url)}"[^>]*>([^<]*)</button>', content
    )
    assert (invites, url in content) == (
        (["Siųsti pakvietimo nuorodą"], True) if is_superuser else ([], False)
    )


@pytest.mark.parametrize("is_superuser", [True, False], ids=["super", "ordinary"])
def test_settings_link_in_the_nav(main_user, client_logged, is_superuser):
    main_user.is_superuser = is_superuser
    main_user.save()

    response = client_logged.get(reverse("bookkeeping:tab_overview"))
    content = response.content.decode("utf-8")

    assert (reverse("users:settings_index") in content) is is_superuser


@pytest.fixture
def ann(main_user):
    main_user.username = "ann"
    main_user.save()
    main_user.journal.title = "ann's books"
    main_user.journal.save()
    return main_user


def test_invite_email_subject(client_logged, ann):
    url = reverse("users:invite")
    client_logged.post(url, {"email": "john@test.com"})

    email = mail.outbox[0].subject

    assert email == "ann invitation"


def test_invite_crypted_link(client_logged, main_user):
    url = reverse("users:invite")
    client_logged.post(url, {"email": "john@test.com"})
    email = mail.outbox[0].body

    token = re.findall(r"http://.*?\/([\w\-]{23,}:[\w\-]{6}:[\w\-]{43})", email)[0]
    signer = TimestampSigner(salt=settings.SALT)
    actual = signer.unsign_object(token, max_age=timedelta(days=3))
    expect = {"jrn": main_user.journal.pk, "usr": main_user.pk}

    assert expect == actual


@time_machine.travel("2020-01-01 12:00:00", tick=False)
def test_invite_body(client_logged, ann):
    url = reverse("users:invite")
    client_logged.post(url, {"email": "john@test.com"})

    assert mail.outbox[0].body == (
        f"ann sent an invitation link http://testserver{url}{_invite_token(ann)}\n"
        "\n"
        "If clicking the link above doesn't work, please copy and paste the URL\n"
        "in a new browser window instead.\n"
    )


INVITE_EXPIRED = (
    "Atrodo, kad jūsų kvietimas nebegalioja. Paprašykite draugo atsiųsti naują nuorodą."
)


def _invite_token(user):
    return TimestampSigner(salt=settings.SALT).sign_object(
        {"jrn": user.journal.pk, "usr": user.pk}
    )


def _invite_url(user):
    return reverse("users:invite_signup", kwargs={"token": _invite_token(user)})


def test_invite_signup_expired_link(client, main_user):
    with time_machine.travel("1974-1-1 1:0:0"):
        url = _invite_url(main_user)

    with time_machine.travel("1974-1-4 1:0:1"):
        content = client.get(url).content.decode("utf-8")

    assert CSRF not in content
    assert INVITE_EXPIRED in content


def test_invite_signup_valid_link(client, main_user):
    content = client.get(_invite_url(main_user)).content.decode("utf-8")

    assert content.count(CSRF) == 1
    assert INVITE_EXPIRED not in content


def test_invite_signup_edited_token(client):
    url = reverse(
        "users:invite_signup",
        kwargs={"token": "x" * 23 + ":" + "x" * 5 + ":" + "x" * 43},
    )
    response = client.get(url)
    content = response.content.decode("utf-8")

    assert INVITE_EXPIRED in content


@pytest.mark.parametrize(
    "token",
    [
        lambda main_user, second_user: {
            "jrn": second_user.journal.pk,
            "usr": main_user.pk,
        },
        lambda main_user, second_user: {
            "jrn": main_user.journal.pk,
            "usr": main_user.pk + 100,
        },
    ],
    ids=["another_journal", "unknown_user"],
)
def test_invite_signup_of_a_missing_inviter_creates_no_user(
    client, main_user, second_user, token
):
    signed = TimestampSigner(salt=settings.SALT).sign_object(
        token(main_user, second_user)
    )
    url = reverse("users:invite_signup", kwargs={"token": signed})

    response = client.post(url, SIGNUP)

    assert response.url == reverse("users:login")
    assert not User.objects.filter(username="john").exists()


def _no_journal(request):
    return {}


def _another_journal(request):
    other = request.getfixturevalue("second_user")
    other.username = "other"
    other.save()
    other.journal.title = "other Journal"
    other.journal.save()
    return {"journal": other.journal.pk}


@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize(
    ("url", "posted", "redirect", "is_superuser", "journal_title", "users", "journals"),
    [
        pytest.param(
            lambda user: reverse("users:signup"),
            _no_journal,
            "bookkeeping:tab_overview",
            True,
            "john Journal",
            {"ann", "john"},
            ["ann's books", "john Journal"],
            id="signup",
        ),
        pytest.param(
            _invite_url,
            _no_journal,
            "users:login",
            False,
            "ann's books",
            {"ann", "john"},
            ["ann's books"],
            id="invite_signup",
        ),
        pytest.param(
            lambda user: reverse("users:signup"),
            _another_journal,
            "bookkeeping:tab_overview",
            True,
            "john Journal",
            {"ann", "other", "john"},
            ["ann's books", "john Journal", "other Journal"],
            id="signup_posting_a_journal",
        ),
        pytest.param(
            _invite_url,
            _another_journal,
            "users:login",
            False,
            "ann's books",
            {"ann", "other", "john"},
            ["ann's books", "other Journal"],
            id="invite_signup_posting_a_journal",
        ),
    ],
)
def test_signup_creates_the_user(
    request,
    client,
    ann,
    url,
    posted,
    redirect,
    is_superuser,
    journal_title,
    users,
    journals,
):
    response = client.post(url(ann), SIGNUP | posted(request))

    user = User.objects.get(username="john")

    assert response.url == reverse(redirect)
    assert set(User.objects.values_list("username", flat=True)) == users
    assert user.is_superuser is is_superuser
    assert user.journal.title == journal_title
    assert sorted(Journal.objects.values_list("title", flat=True)) == journals


def test_user_delete_other_user_get_form(client_logged, second_user):
    url = reverse("users:settings_users_delete", kwargs={"pk": second_user.pk})
    response = client_logged.get(url)

    assert response.status_code == 404


def test_user_delete_other_user_post_form(client_logged, second_user):
    url = reverse("users:settings_users_delete", kwargs={"pk": second_user.pk})
    client_logged.post(url)

    assert User.objects.all().count() == 2
