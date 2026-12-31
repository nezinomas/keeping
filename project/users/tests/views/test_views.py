import re
from http import HTTPStatus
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

from ....core.tests.utils import (
    CSRF,
    ONE_BUNDLE,
    REQUIRED,
    STALE_LINE,
    bundles,
    element,
    field_errors,
    form_alerts,
)
from ....expenses.tests.factories import ExpenseTypeFactory
from ....journals.models import Journal
from ...models import User
from ..factories import UserFactory
from .utils import ANN_LOGIN, SIGNUP, as_ann, delete_url, year_cover

pytestmark = pytest.mark.django_db


@pytest.fixture
def ann(main_user):
    return as_ann(main_user)


@pytest.fixture
def ann_logged(client, ann):
    client.force_login(ann)
    return client


def _ann_logs_in_with(year, month):
    def act(client):
        as_ann(UserFactory(year=year, month=month))
        return client.post(reverse("users:login"), ANN_LOGIN, follow=True)

    return act


@pytest.mark.no_main_user
@time_machine.travel("2000-12-15")
@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize(
    "act, title, kept",
    [
        pytest.param(
            _ann_logs_in_with(None, None),
            "ann's books",
            (2000, 12),
            id="empty_year_month",
        ),
        pytest.param(
            _ann_logs_in_with(1999, 3), "ann's books", (1999, 3), id="set_year_month"
        ),
        pytest.param(
            lambda client: client.post(
                reverse("users:signup"), SIGNUP | {"username": "ann"}, follow=True
            ),
            "ann Journal",
            (2000, 12),
            id="signup",
        ),
    ],
)
def test_a_login_or_signup_lands_on_the_overview_filling_an_empty_year_month(
    client, act, title, kept
):
    response = act(client)
    user = User.objects.get(username="ann")

    assert (
        response.redirect_chain,
        client.session[SESSION_KEY],
        response.context["user"].journal.title,
        (user.year, user.month),
    ) == ([("/", 302)], str(user.pk), title, kept)


LOGIN_FOOTER = re.compile(element("div", "login-footer") + r"[^>]*>(.*?)</div>", re.S)
LINK = re.compile(r'<a href="([^"]*)">([^<]*)</a>')


def test_a_refused_login_says_why(client, ann):
    response = client.post(reverse("users:login"), ANN_LOGIN | {"password": "xxx"})

    assert form_alerts(response.content.decode()) == [
        "Įveskite teisingą vartotojo vardas ir slaptažodį. Abiejuose laukuose didžiosios "
        "mažosios raidės skiriasi."
    ]


@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize(
    "visit, links",
    [
        pytest.param(
            lambda client: client.post(
                reverse("users:login"), {"username": "xxx", "password": "xxx"}
            ),
            lambda: [(reverse("users:password_reset"), "Pamiršai slaptažodį?")],
            id="login_errors",
        ),
        pytest.param(
            lambda client: client.get(reverse("users:login")),
            lambda: [(reverse("users:signup"), "Užsiregistruoti")],
            id="login",
        ),
        pytest.param(
            lambda client: client.get(reverse("users:signup")),
            lambda: [(reverse("users:login"), "Prisijungti")],
            id="signup",
        ),
        pytest.param(
            lambda client: client.post(
                reverse("users:signup"), SIGNUP | {"password2": "xxx"}
            ),
            lambda: [(reverse("users:login"), "Prisijungti")],
            id="signup_errors",
        ),
        pytest.param(
            lambda client: client.post(
                _invite_url(UserFactory(username="ana", email=INVITED)), SIGNUP
            ),
            lambda: [(reverse("users:login"), "Prisijungti")],
            id="used_invite",
        ),
    ],
)
def test_page_links(client, visit, links):
    response = visit(client)
    content = response.content.decode("utf-8")
    footer = LOGIN_FOOTER.search(content).group(1)
    on_page = [
        url
        for url in map(reverse, ["users:password_reset", "users:signup", "users:login"])
        if f'href="{url}"' in content
    ]

    expected = links()

    assert (response.status_code, LINK.findall(footer), on_page) == (
        HTTPStatus.OK,
        expected,
        [url for url, _ in expected],
    )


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
    "url_name, can_sign_up",
    [
        pytest.param("users:logout", True, id="logout"),
        pytest.param("users:password_change", True, id="password_change"),
        pytest.param("users:invite", True, id="invite"),
        pytest.param("users:settings_index", True, id="settings_index"),
        pytest.param("users:signup", False, id="signup_closed"),
    ],
)
def test_anonymous_user_is_sent_to_login(client, monkeypatch, url_name, can_sign_up):
    monkeypatch.setitem(settings.ENV, "CAN_SIGN_UP", can_sign_up)

    response = client.get(reverse(url_name), follow=True)

    assert response.status_code == 200
    assert response.resolver_match.view_name == "users:login"


@pytest.mark.parametrize("can_sign_up", [True, False])
@pytest.mark.parametrize(
    "ask",
    [
        pytest.param(lambda client, url: client.get(url), id="get"),
        pytest.param(lambda client, url: client.post(url, SIGNUP), id="post"),
    ],
)
def test_a_logged_in_user_is_led_from_signup_to_the_overview(
    client_logged, main_user, monkeypatch, ask, can_sign_up
):
    monkeypatch.setitem(settings.ENV, "CAN_SIGN_UP", can_sign_up)

    response = ask(client_logged, reverse("users:signup"))

    assert (response.status_code, response.headers.get("Location")) == (302, "/")
    assert list(User.objects.all()) == [main_user]


# no webtest's Back shows it: Playwright turns the browser's page cache off
@override_settings(ENV={"CAN_SIGN_UP": True})
def test_the_browser_keeps_no_copy_of_the_signup_form(client):
    response = client.get(reverse("users:signup"))

    assert "no-store" in response.headers["Cache-Control"]


@pytest.fixture
def members_journal(main_user):
    """`main_user` turned a member of a Journal with a superuser and another member."""
    journal = main_user.journal
    journal.title = "Mine"
    journal.lang = "lt"
    journal.unnecessary_savings = False
    journal.unnecessary_expenses = "[]"
    journal.save()
    main_user.is_superuser = False
    main_user.save()
    return SimpleNamespace(
        journal=journal,
        boss=UserFactory(
            username="boss", email="boss@b.lt", is_superuser=True, journal=journal
        ),
        cid=UserFactory(
            username="cid", email="cid@c.lt", is_superuser=False, journal=journal
        ),
        food=ExpenseTypeFactory(title="Food", journal=journal),
    )


def _state_of(journal):
    journal.refresh_from_db()
    return (
        set(User.objects.filter(journal=journal, is_active=True)),
        (
            journal.title,
            journal.lang,
            journal.unnecessary_savings,
            journal.unnecessary_expenses,
        ),
        mail.outbox,
    )


@pytest.mark.parametrize(
    "headers, status, location, hx_redirect",
    [
        pytest.param({}, 302, "/", None, id="page"),
        pytest.param({"HX-Request": "true"}, 200, None, "/", id="htmx"),
    ],
)
@pytest.mark.parametrize(
    "act",
    [
        pytest.param(
            lambda client, seed, headers: client.get(
                reverse("users:invite"), headers=headers
            ),
            id="invite_form",
        ),
        pytest.param(
            lambda client, seed, headers: client.post(
                reverse("users:invite"), {"email": "dan@d.lt"}, headers=headers
            ),
            id="invite",
        ),
        pytest.param(
            lambda client, seed, headers: client.get(
                reverse("users:settings_index"), headers=headers
            ),
            id="settings_index",
        ),
        pytest.param(
            lambda client, seed, headers: client.get(
                reverse("users:tab_users"), headers=headers
            ),
            id="tab_users",
        ),
        pytest.param(
            lambda client, seed, headers: client.get(
                delete_url(seed.cid), headers=headers
            ),
            id="settings_users_delete",
        ),
        pytest.param(
            lambda client, seed, headers: client.get(
                "/settings/unnecessary/", headers=headers
            ),
            id="the_old_unnecessary_tab",
        ),
        pytest.param(
            lambda client, seed, headers: client.get(
                reverse("users:tab_journal"), headers=headers
            ),
            id="tab_journal",
        ),
        pytest.param(
            lambda client, seed, headers: client.get(
                "/settings/journal/months/", headers=headers
            ),
            id="cut_months",
        ),
        pytest.param(
            lambda client, seed, headers: client.post(
                delete_url(seed.boss), headers=headers
            ),
            id="delete_the_superuser",
        ),
        pytest.param(
            lambda client, seed, headers: client.post(
                delete_url(seed.cid), headers=headers
            ),
            id="delete_a_member",
        ),
        pytest.param(
            lambda client, seed, headers: client.post(
                reverse("users:tab_journal"),
                {
                    "lang": "en",
                    "title": "Theirs",
                    "savings": True,
                    "choices": [seed.food.pk],
                },
                headers=headers,
            ),
            id="journal",
        ),
        pytest.param(
            lambda client, seed, headers: client.post(
                reverse("users:settings_index"),
                {"lang": "en", "title": "Theirs"},
                headers=headers,
            ),
            id="settings_index_save",
        ),
    ],
)
def test_a_member_is_turned_back_to_the_overview(
    main_user,
    client_logged,
    members_journal,
    act,
    headers,
    status,
    location,
    hx_redirect,
):
    seed = members_journal

    response = act(client_logged, seed, headers)
    actual = (
        response.status_code,
        response.get("Location"),
        response.get("HX-Redirect"),
        "HX-Request" in response["Vary"].split(", "),
        SESSION_KEY in client_logged.session,
        *_state_of(seed.journal),
    )

    assert actual == (
        status,
        location,
        hx_redirect,
        True,
        True,
        {main_user, seed.boss, seed.cid},
        ("Mine", "lt", False, "[]"),
        [],
    )


def test_a_member_turned_back_lands_on_the_overview(
    main_user, client_logged, members_journal
):
    seed = members_journal

    response = client_logged.get(reverse("users:invite"), follow=True)
    actual = (
        response.status_code,
        response.redirect_chain,
        *_state_of(seed.journal),
    )

    assert actual == (
        200,
        [("/", 302)],
        {main_user, seed.boss, seed.cid},
        ("Mine", "lt", False, "[]"),
        [],
    )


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
            lambda request: request.getfixturevalue("ann_logged"),
            lambda: User.objects.get().check_password(ANN_LOGIN["password"]),
            ["old_password", "new_password1", "new_password2"],
            id="password_change",
        ),
    ],
)
def test_an_empty_form_is_refused_naming_each_field_required(
    request, url_name, client_of, saved_nothing, fields
):
    response = client_of(request).post(reverse(url_name), {})

    assert field_errors(response.content.decode()) == [
        (field, REQUIRED) for field in fields
    ]
    assert saved_nothing()


PASTE_HINT = (
    "If clicking the link above doesn't work, please copy and paste the URL\n"
    "in a new browser window instead.\n"
)


def _reset_mail_of(user):
    return (
        [user.email],
        "Please reset your password",
        "Hi there,\n"
        "\n"
        f"Someone asked for a password reset for the email address {user.email}.\n"
        "Follow the link below:\n"
        f"http://testserver{_confirm_url_of(user)}\n"
        "\n"
        f"In case you forgot your username: {user.username}\n"
        "\n"
        f"{PASTE_HINT}"
        "\n"
        "If you've received this mail in error, it's likely that another user entered\n"
        "your email address by mistake while trying to reset a password. If you didn't\n"
        "initiate the request, you don't need to take any further action and can safely\n"
        "disregard this email.\n"
        "\n"
        "Thanks,\n"
        "Audrius\n",
    )


@time_machine.travel("2020-01-01 12:00:00", tick=False)
@pytest.mark.parametrize(
    "email, mails",
    [
        pytest.param(
            "forgetful@x.lt", lambda user: [_reset_mail_of(user)], id="known_email"
        ),
        pytest.param("xxx@xxx.yy", lambda user: [], id="unknown_email"),
    ],
)
def test_password_reset_lands_on_done_mailing_only_a_known_address(
    client, email, mails
):
    user = UserFactory(username="forgetful", email="forgetful@x.lt")

    response = client.post(
        reverse("users:password_reset"), {"email": email}, follow=True
    )

    assert (
        response.resolver_match.url_name,
        [(sent.to, sent.subject, sent.body) for sent in mail.outbox],
    ) == ("password_reset_done", mails(user))


def _confirm_url_of(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)

    return reverse(
        "users:password_reset_confirm", kwargs={"uidb64": uid, "token": token}
    )


def _stale_confirm_url():
    user = UserFactory()
    url = _confirm_url_of(user)
    user.set_password("xxx")
    user.save()
    return url


CLOSE_BUTTON = (
    element("button", "button-secondary", "glyph-close", "modal-close")
    + r'(?=[^>]*\stype="button")(?![^>]*\s(?:autofocus|disabled)\b)'
    r"[^>]*>\s*Uždaryti\s*</button>"
)
# the invite's form from its tag to its footer's close button, no `</form>` between
INVITE_TO_CLOSE = (
    rf"{element('form', 'modal-form')}"
    r'(?=[^>]*\sid="invite-form")(?=[^>]*\stabindex="-1")(?s:(?:(?!</form>).)*)'
    rf"{element('div', 'modal-footer')}[^>]*>\s*{CLOSE_BUTTON}\s*"
)
# a control that submits its form: invite's submit (`id="submit"`), a button not
# typed `button` or `reset` (a bare `<button>` submits), a submit or image input
SUBMIT_CONTROL = (
    r'\sid="submit"'
    r'|<button\b(?![^>]*\stype="(?:button|reset)")'
    r'|<input\b[^>]*\stype="(?:submit|image)"'
)


def _link(url_name, label):
    return rf'<a href="{re.escape(reverse(url_name))}">{re.escape(label)}</a>'


def _alert_success(text):
    return rf"{element('div', 'alert-success')}[^>]*>\s*{text}\s*</div>"


def _card_text(text):
    return rf"<p>{re.escape(text)}</p>"


def _submit(label):
    button = element("button", "button-active", "button-primary")
    return rf'{button}(?=[^>]*\stype="submit")[^>]*>{re.escape(label)}</button>'


def _visitor(request):
    return request.getfixturevalue("client")


def _member(request):
    return request.getfixturevalue("client_logged")


@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize(
    "client_of, url, markup, count",
    [
        pytest.param(
            _member,
            lambda: reverse("users:password_change_done"),
            lambda: _alert_success(r"<strong>Sėkmė!</strong> Slaptažodis pakeistas!"),
            1,
            id="change_done_alert",
        ),
        pytest.param(
            _member,
            lambda: reverse("users:password_change_done"),
            lambda: _link("bookkeeping:tab_overview", "Grįžti į pagrindinį puslapį"),
            1,
            id="change_done_home_link",
        ),
        pytest.param(
            _visitor,
            lambda: reverse("users:password_reset_complete"),
            lambda: r"<h3>Slaptažodis pakeistas!</h3>",
            1,
            id="reset_complete_heading",
        ),
        pytest.param(
            _visitor,
            lambda: reverse("users:password_reset_complete"),
            lambda: _alert_success(
                re.escape("Sėkmingai pakeitėte slaptažodį! Dabar galite prisijungti.")
            ),
            1,
            id="reset_complete_alert",
        ),
        pytest.param(
            _visitor,
            lambda: reverse("users:password_reset_complete"),
            lambda: _link("users:login", "Grįžti į prisijungimo puslapį"),
            1,
            id="reset_complete_login_link",
        ),
        pytest.param(
            _visitor,
            lambda: reverse("users:password_reset_done"),
            lambda: _link("users:login", "Grįžti į prisijungimo puslapį"),
            1,
            id="reset_done_login_link",
        ),
        pytest.param(
            _visitor,
            lambda: _confirm_url_of(UserFactory(username="ana", email="ana@ana.lt")),
            lambda: r"<h3>Keisti <b>ana</b> slaptažodį </h3>",
            1,
            id="reset_confirm_heading",
        ),
        pytest.param(
            _visitor,
            lambda: _confirm_url_of(UserFactory(username="ana", email="ana@ana.lt")),
            lambda: _submit("Keisti slaptažodį"),
            1,
            id="reset_confirm_submit",
        ),
        pytest.param(
            _visitor,
            lambda: reverse("users:password_reset"),
            lambda: _card_text(
                "Įveskite savo el. pašto adresą ir sistema atsiųs nuorodą, kad "
                "atstatytumėte slaptažodį."
            ),
            1,
            id="reset_card_text",
        ),
        pytest.param(
            _visitor,
            lambda: reverse("users:password_reset_done"),
            lambda: _card_text(
                "Patikrinkite el. pašto dėžutę, joje turi būti laiškas su "
                "slaptažodžio atstatymo nuoroda. Jei laiško negausite per kelias "
                "minutes, patikrinkite šlamšto aplanką."
            ),
            1,
            id="reset_done_card_text",
        ),
        pytest.param(
            _visitor,
            lambda: reverse("users:login"),
            lambda: _submit("Prisijungti"),
            1,
            id="login_submit",
        ),
        pytest.param(
            _visitor,
            lambda: reverse("users:signup"),
            lambda: _submit("Užsiregistruoti"),
            1,
            id="signup_submit",
        ),
        pytest.param(
            _visitor,
            lambda: reverse("users:password_reset"),
            lambda: _submit("Siųsti slaptažodžio atstatymo nuorodą"),
            1,
            id="reset_submit",
        ),
        pytest.param(
            _visitor,
            _stale_confirm_url,
            lambda: (
                rf"{element('a', 'button-secondary')}"
                rf'[^>]*\shref="{re.escape(reverse("users:password_reset"))}"[^>]*>'
                r"Prašyti naujos slaptažodžio atstatymo nuorodos</a>"
            ),
            1,
            id="stale_reset_link_offers_a_new_one",
        ),
        pytest.param(
            _visitor,
            _stale_confirm_url,
            lambda: (
                rf"{element('div', 'alert-danger')}[^>]*>Atrodo, kad spustelėjote "
                r"negaliojančią slaptažodžio atstatymo nuorodą\. "
            ),
            1,
            id="stale_reset_link_says_so",
        ),
        pytest.param(
            _member,
            lambda: reverse("users:password_change"),
            lambda: _submit("Keisti slaptažodį"),
            1,
            id="change_submit",
        ),
        pytest.param(
            _visitor,
            lambda: _invite_url(UserFactory(username="ana", email="ana@ana.lt")),
            lambda: _submit("Užsiregistruoti"),
            1,
            id="invite_signup_submit",
        ),
        pytest.param(
            _visitor,
            lambda: _invite_url(UserFactory(username="ana", email="ana@ana.lt")),
            lambda: (
                r'<input\b(?=[^>]*\sname="email")(?=[^>]*\sdisabled\b)'
                rf'[^>]*\svalue="{re.escape(INVITED)}"'
            ),
            1,
            id="invite_signup_locks_its_address",
        ),
        pytest.param(
            _visitor,
            lambda: _invite_url(UserFactory(username="ana", email="ana@ana.lt")),
            lambda: _link("users:login", "Prisijungti"),
            1,
            id="invite_signup_login_link",
        ),
        pytest.param(
            _member,
            lambda: reverse("users:invite"),
            lambda: (
                rf'<form\b[^>]*\sid="invite-form"[^>]*\shx-post="{reverse("users:invite")}"'
            ),
            1,
            id="invite_posts_to_itself",
        ),
        pytest.param(
            _member,
            lambda: reverse("users:invite"),
            lambda: rf"{element('h5', 'modal-title')}[^>]*>Pakvietimas</h5>",
            1,
            id="invite_title",
        ),
        pytest.param(
            _member,
            lambda: reverse("users:invite"),
            lambda: (
                rf"{element('button', 'button-close', 'modal-close')}"
                r'(?=[^>]*\stype="button")[^>]*\saria-label="Uždaryti"></button>'
            ),
            1,
            id="invite_close_mark",
        ),
        pytest.param(
            _member,
            lambda: reverse("users:invite"),
            lambda: CLOSE_BUTTON,
            1,
            id="invite_close_button",
        ),
        pytest.param(
            _member,
            lambda: reverse("users:invite_done"),
            lambda: (
                rf"{element('div', 'modal-body')}[^>]*>\s*"
                r"<p>Laiškas išsiųstas</p>\s*</div>"
            ),
            1,
            id="invite_done_says_the_email_was_sent",
        ),
        pytest.param(
            _member,
            lambda: reverse("users:invite"),
            lambda: (
                rf"{INVITE_TO_CLOSE}"
                rf"{element('button', 'button-secondary', 'button-primary', 'glyph-check')}"
                r'[^>]*\stype="submit"[^>]*\sid="submit"[^>]*>'
                r"\s*Siųsti pakvietimą\s*</button>\s*</div>\s*</form>"
            ),
            1,
            id="invite_draws_its_submit",
        ),
        pytest.param(
            _member,
            lambda: reverse("users:invite"),
            lambda: STALE_LINE,
            1,
            id="invite_holds_the_stale_line_hidden",
        ),
        pytest.param(
            _member,
            lambda: reverse("users:invite_done"),
            lambda: rf"{INVITE_TO_CLOSE}</div>\s*</form>",
            1,
            id="invite_done_draws_no_submit",
        ),
        pytest.param(
            _member,
            lambda: reverse("users:invite_done"),
            lambda: SUBMIT_CONTROL,
            0,
            id="invite_done_page_draws_no_submit",
        ),
        pytest.param(
            _member,
            lambda: reverse("users:tab_journal"),
            lambda: _submit("Atnaujinti"),
            1,
            id="settings_submit",
        ),
    ],
)
def test_a_users_page_draws_its_parts(request, client_of, url, markup, count):
    content = client_of(request).get(url(), follow=True).content.decode("utf-8")

    assert len(re.findall(markup(), content)) == count


PAPER_MAIN = re.compile(element("main", "paper-skin"))


LOGIN_PAGES = [
    pytest.param(_visitor, lambda: reverse("users:login"), id="login"),
    pytest.param(_visitor, lambda: reverse("users:signup"), id="signup"),
    pytest.param(
        _visitor,
        lambda: _invite_url(UserFactory(username="ana", email="ana@ana.lt")),
        id="invite_signup",
    ),
    pytest.param(_visitor, lambda: reverse("users:password_reset"), id="reset"),
    pytest.param(
        _visitor, lambda: reverse("users:password_reset_done"), id="reset_done"
    ),
    pytest.param(
        _visitor,
        lambda: _confirm_url_of(UserFactory(username="ana", email="ana@ana.lt")),
        id="reset_confirm",
    ),
    pytest.param(
        _visitor,
        lambda: reverse("users:password_reset_complete"),
        id="reset_complete",
    ),
    pytest.param(_member, lambda: reverse("users:password_change"), id="change"),
    pytest.param(
        _member, lambda: reverse("users:password_change_done"), id="change_done"
    ),
]


@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize("client_of, url", LOGIN_PAGES)
def test_a_login_page_wears_paper(request, client_of, url):
    content = client_of(request).get(url(), follow=True).content.decode("utf-8")

    assert (bundles(content), len(PAPER_MAIN.findall(content))) == (
        ONE_BUNDLE,
        1,
    )


@time_machine.travel("2004-02-29", tick=False)
@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize(
    "client_of, url",
    [
        *LOGIN_PAGES,
        pytest.param(_visitor, _stale_confirm_url, id="stale_reset_link"),
        pytest.param(_visitor, lambda: EDITED_INVITE_URL, id="edited_invite"),
    ],
)
def test_a_login_page_wears_the_year(request, main_user, client_of, url):
    main_user.year = 1974
    main_user.save()

    content = client_of(request).get(url(), follow=True).content.decode("utf-8")

    assert year_cover(content) == (
        ["2004"],
        [("gone",)] * 59 + [("today",)] + [()] * 306,
        ["Sausis", "60 / 366", "Gruodis"],
    )


FORM = re.compile(r"<form\b.*?</form>", re.S)


INPUT = re.compile(r"<input\b[^>]*>")
CSRF_INPUT = ("hidden", "csrfmiddlewaretoken")
NEXT_INPUT = ("hidden", "next")
NEW_PASSWORDS = [("password", "new_password1"), ("password", "new_password2")]


def _inputs(markup):
    """Each input's (type, name), in page order."""
    return [
        (
            re.search(r'type="([^"]*)"', tag).group(1),
            re.search(r'name="([^"]*)"', tag).group(1),
        )
        for tag in INPUT.findall(markup)
    ]


@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize(
    "client_of, url, inputs",
    [
        (
            _visitor,
            lambda: reverse("users:signup"),
            [
                CSRF_INPUT,
                NEXT_INPUT,
                ("text", "username"),
                ("email", "email"),
                ("password", "password1"),
                ("password", "password2"),
            ],
        ),
        (
            _member,
            lambda: reverse("users:password_reset"),
            [CSRF_INPUT, NEXT_INPUT, ("email", "email")],
        ),
        (
            _member,
            lambda: _confirm_url_of(UserFactory()),
            [CSRF_INPUT, NEXT_INPUT, *NEW_PASSWORDS],
        ),
        (
            _member,
            lambda: reverse("users:password_change"),
            [CSRF_INPUT, NEXT_INPUT, ("password", "old_password"), *NEW_PASSWORDS],
        ),
        (_member, lambda: reverse("users:invite"), [CSRF_INPUT, ("email", "email")]),
    ],
    ids=[
        "signup",
        "password_reset",
        "password_reset_confirm",
        "password_change",
        "invite",
    ],
)
def test_a_page_draws_its_inputs_in_its_one_form(request, client_of, url, inputs):
    content = client_of(request).get(url(), follow=True).content.decode("utf-8")

    assert (
        [_inputs(form) for form in FORM.findall(content)],
        _inputs(content),
    ) == ([inputs], inputs)


NEW_PASSWORD = "Zq7!mxPl93k-new"


@pytest.mark.parametrize(
    "seen, expected",
    [
        pytest.param(
            lambda response, client: response.resolver_match.url_name,
            "password_change_done",
            id="lands_on_done",
        ),
        pytest.param(
            lambda response, client: (
                User.objects.get().check_password(ANN_LOGIN["password"]),
                User.objects.get().check_password(NEW_PASSWORD),
            ),
            (False, True),
            id="changes_the_password",
        ),
        pytest.param(
            lambda response, client: (
                client.get(reverse("bookkeeping:tab_overview")).wsgi_request.user
            ).get_username(),
            "ann",
            id="keeps_the_login",
        ),
    ],
)
def test_a_password_change_post(ann_logged, seen, expected):
    response = ann_logged.post(
        reverse("users:password_change"),
        {
            "old_password": ANN_LOGIN["password"],
            "new_password1": NEW_PASSWORD,
            "new_password2": NEW_PASSWORD,
        },
        follow=True,
    )

    assert seen(response, ann_logged) == expected


# the user's menu and a phone's sheet each hold it, as the bar and its sheet the invite
SETTINGS_LINK = r'<a\b[^>]*\shref="URL"[^>]*>([^<]*)</a>'
INVITE_BUTTON = r'<button\b[^>]*\shx-get="URL"[^>]*>([^<]*)</button>'


@pytest.mark.parametrize(
    "is_superuser, page, link, pattern, expected",
    [
        pytest.param(
            True,
            "bookkeeping:tab_overview",
            "users:settings_index",
            SETTINGS_LINK,
            (["Nustatymai"] * 2, 2, True),
            id="settings-super",
        ),
        pytest.param(
            False,
            "bookkeeping:tab_overview",
            "users:settings_index",
            SETTINGS_LINK,
            ([], 0, False),
            id="settings-ordinary",
        ),
        pytest.param(
            True,
            "users:settings_index",
            "users:invite",
            INVITE_BUTTON,
            (["Siųsti pakvietimo nuorodą"] * 2, 2, True),
            id="invite-super",
        ),
    ],
)
def test_a_superusers_link_draws_for_a_superuser_alone(
    main_user, client_logged, is_superuser, page, link, pattern, expected
):
    main_user.is_superuser = is_superuser
    main_user.save()

    response = client_logged.get(reverse(page), follow=True)
    content = response.content.decode("utf-8")

    url = reverse(link)
    labels = re.findall(pattern.replace("URL", re.escape(url)), content)
    assert (labels, content.count(f'"{url}"'), url in content) == expected


@time_machine.travel("2020-01-01 12:00:00", tick=False)
def test_an_invite_mails_the_invitee_its_signed_link(ann_logged, ann):
    url = reverse("users:invite")
    ann_logged.post(url, {"email": "john@test.com"})

    assert [
        (sent.to, sent.from_email, sent.subject, sent.body) for sent in mail.outbox
    ] == [
        (
            ["john@test.com"],
            "ann@ann.lt",
            "ann invitation",
            f"ann sent an invitation link http://testserver{_invite_url(ann)}\n"
            "\n"
            f"{PASTE_HINT}",
        )
    ]


INVITE_EXPIRED = (
    "Atrodo, kad jūsų kvietimas nebegalioja. Paprašykite draugo atsiųsti naują nuorodą."
)


def _signed_url(payload):
    token = TimestampSigner(salt=settings.SALT).sign_object(payload)
    return reverse("users:invite_signup", kwargs={"token": token})


INVITED = "john@test.com"


def _invite_url(user):
    return _signed_url({"jrn": user.journal.pk, "usr": user.pk, "email": INVITED})


def _invite_without_an_address(user):
    return _signed_url({"jrn": user.journal.pk, "usr": user.pk})


# a token the `token` converter accepts whose signature matches nothing
EDITED_INVITE_URL = reverse(
    "users:invite_signup", kwargs={"token": "x" * 23 + ":" + "x" * 5 + ":" + "x" * 43}
)


SIGN_UP_FORM = re.compile(element("form", "login-form") + rf"[^>]*>\s*<input {CSRF}")
BROKEN_INVITE = re.compile(
    element("p", "broken-invite-link") + rf"[^>]*>{re.escape(INVITE_EXPIRED)}</p>"
)


# an invite lives three days: signed at this moment, it is stale on the 4th at 1:00:01
EXPIRED_SIGNING = "1974-1-1 1:0:0"


def _invite_signed_at(moment):
    def _url(user):
        with time_machine.travel(moment, tick=False):
            return _invite_url(user)

    return _url


@time_machine.travel("1974-1-4 1:0:1", tick=False)
@pytest.mark.parametrize(
    "url, forms, broken",
    [
        pytest.param(_invite_signed_at("1974-1-4 1:0:1"), 1, 0, id="valid"),
        pytest.param(_invite_signed_at("1974-1-1 1:0:1"), 1, 0, id="three_days_old"),
        pytest.param(_invite_signed_at(EXPIRED_SIGNING), 0, 1, id="expired"),
        pytest.param(lambda user: EDITED_INVITE_URL, 0, 1, id="edited"),
        pytest.param(_invite_without_an_address, 0, 1, id="without_an_address"),
    ],
)
def test_an_invite_link_draws_the_sign_up_form_unless_it_is_bad(
    client, main_user, url, forms, broken
):
    content = client.get(url(main_user)).content.decode("utf-8")

    assert (
        len(SIGN_UP_FORM.findall(content)),
        content.count(CSRF),
        len(BROKEN_INVITE.findall(content)),
        content.count(INVITE_EXPIRED),
    ) == (forms, forms, broken, broken)


def _no_journal(request):
    return {}


def _other(request):
    other = request.getfixturevalue("second_user")
    other.username = "other"
    other.save()
    other.journal.title = "other Journal"
    other.journal.save()
    return other


def _another_journal(request):
    return {"journal": _other(request).journal.pk}


@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize(
    ("url", "posted", "answer", "logged_in", "users", "johns", "journals"),
    [
        pytest.param(
            lambda request, user: reverse("users:signup"),
            _no_journal,
            lambda: (302, reverse("bookkeeping:tab_overview"), 0),
            ["john"],
            {"ann", "john"},
            {"john": ("john@dot.com", True, "john Journal")},
            ["ann's books", "john Journal"],
            id="signup",
        ),
        pytest.param(
            lambda request, user: _invite_url(user),
            _no_journal,
            lambda: (302, reverse("users:login"), 0),
            [],
            {"ann", "john"},
            {"john": (INVITED, False, "ann's books")},
            ["ann's books"],
            id="invite_signup",
        ),
        pytest.param(
            lambda request, user: reverse("users:signup"),
            _another_journal,
            lambda: (302, reverse("bookkeeping:tab_overview"), 0),
            ["john"],
            {"ann", "other", "john"},
            {"john": ("john@dot.com", True, "john Journal")},
            ["ann's books", "john Journal", "other Journal"],
            id="signup_posting_a_journal",
        ),
        pytest.param(
            lambda request, user: _invite_url(user),
            _another_journal,
            lambda: (302, reverse("users:login"), 0),
            [],
            {"ann", "other", "john"},
            {"john": (INVITED, False, "ann's books")},
            ["ann's books", "other Journal"],
            id="invite_signup_posting_a_journal",
        ),
        pytest.param(
            lambda request, user: _signed_url(
                {
                    "jrn": _other(request).journal.pk,
                    "usr": user.pk,
                    "email": INVITED,
                }
            ),
            _no_journal,
            lambda: (302, reverse("users:login"), 0),
            [],
            {"ann", "other"},
            {},
            ["ann's books", "other Journal"],
            id="invite_of_another_journal",
        ),
        pytest.param(
            lambda request, user: _signed_url(
                {"jrn": user.journal.pk, "usr": user.pk + 100, "email": INVITED}
            ),
            _no_journal,
            lambda: (302, reverse("users:login"), 0),
            [],
            {"ann"},
            {},
            ["ann's books"],
            id="invite_of_an_unknown_user",
        ),
        pytest.param(
            lambda request, user: _invite_signed_at(EXPIRED_SIGNING)(user),
            _no_journal,
            lambda: (200, "", 1),
            [],
            {"ann"},
            {},
            ["ann's books"],
            id="invite_expired",
        ),
        pytest.param(
            lambda request, user: EDITED_INVITE_URL,
            _no_journal,
            lambda: (200, "", 1),
            [],
            {"ann"},
            {},
            ["ann's books"],
            id="invite_edited",
        ),
        pytest.param(
            lambda request, user: _invite_without_an_address(user),
            _no_journal,
            lambda: (200, "", 1),
            [],
            {"ann"},
            {},
            ["ann's books"],
            id="invite_without_an_address",
        ),
    ],
)
def test_a_sign_up_post_creates_the_user_unless_its_invite_is_bad(
    request, client, ann, url, posted, answer, logged_in, users, johns, journals
):
    response = client.post(url(request, ann), SIGNUP | posted(request))
    session_user = client.session.get(SESSION_KEY, 0)

    assert (
        response.status_code,
        response.get("Location", ""),
        response.content.decode("utf-8").count(INVITE_EXPIRED),
    ) == answer()
    assert (
        list(User.objects.filter(pk=session_user).values_list("username", flat=True))
        == logged_in
    )
    assert set(User.objects.values_list("username", flat=True)) == users
    assert {
        user.username: (user.email, user.is_superuser, user.journal.title)
        for user in User.objects.filter(username="john")
    } == johns
    assert sorted(Journal.objects.values_list("title", flat=True)) == journals


def _sign_up_through(client, url, username, posted):
    account = {key: value for key, value in SIGNUP.items() if key != "email"}
    return client.post(url, account | {"username": username} | posted)


def test_an_invite_signs_up_its_own_address_when_none_is_posted(client, ann):
    # a browser leaves a locked field out of its post
    _sign_up_through(client, _invite_url(ann), "john", {})

    assert list(
        User.objects.exclude(pk=ann.pk).values_list(
            "username", "email", "journal__title"
        )
    ) == [("john", INVITED, "ann's books")]


@pytest.mark.parametrize(
    "posted",
    [
        pytest.param({}, id="no_address"),
        pytest.param({"email": "kim@kim.lt"}, id="another_address"),
    ],
)
def test_a_used_invite_makes_no_second_user(client, ann, posted):
    url = _invite_url(ann)
    _sign_up_through(client, url, "john", {})

    response = _sign_up_through(client, url, "kim", posted)

    assert response.context["form"].errors == {
        "email": ["Vartotojas su šiuo Email jau egzistuoja."]
    }
    assert set(User.objects.values_list("username", flat=True)) == {"ann", "john"}


@pytest.mark.parametrize(
    "act",
    [lambda client, url: client.get(url), lambda client, url: client.post(url)],
    ids=["get", "post"],
)
@pytest.mark.parametrize(
    "whose",
    [lambda main, second: main, lambda main, second: second],
    ids=["self", "another_journal"],
)
def test_a_user_of_another_journal_or_self_is_not_deleted(
    client_logged, main_user, second_user, act, whose
):
    response = act(client_logged, delete_url(whose(main_user, second_user)))

    assert (response.status_code, set(User.objects.values_list("pk", flat=True))) == (
        404,
        {main_user.pk, second_user.pk},
    )
