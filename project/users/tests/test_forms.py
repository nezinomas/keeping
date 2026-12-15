from datetime import date

import pytest

from ..forms import InviteForm, SignUpForm
from .factories import UserFactory
from .views.utils import SIGNUP

pytestmark = [pytest.mark.django_db, pytest.mark.no_main_user]

TODAY = date(1999, 2, 2)

TAKEN = "Vartotojas su šiuo Email jau egzistuoja."
OWN = "Įvedėte savo Email."

# a valid address one character longer than User.email holds
EMAIL_255 = "a" * 64 + "@" + "b" * 63 + "." + "c" * 63 + "." + "d" * 59 + ".lt"


def _admin():
    return UserFactory(username="ann", email="ann@ann.lt")


def test_signup_cleans_the_posted_values():
    form = SignUpForm(data=SIGNUP)

    assert form.is_valid()
    # a list, not a dict: the form asks in this order
    assert list(form.cleaned_data.items()) == list(SIGNUP.items())


def _sign_up(email):
    return SignUpForm(data=SIGNUP | {"email": email})


def _invite(email):
    return InviteForm(user=_admin(), today=TODAY, data={"email": email})


@pytest.mark.parametrize("fill", [_sign_up, _invite], ids=["signup", "invite"])
@pytest.mark.parametrize(
    "email",
    [
        pytest.param("kim@kim.lt", id="email_exists"),
        pytest.param("KIM@kim.lt", id="email_exists_other_case"),
        pytest.param("yan@y.yy", id="email_stored_in_other_case"),
        pytest.param("kim@kím.lt", id="email_exists_accented"),
        pytest.param("zoe@z.zz", id="email_stored_accented"),
    ],
)
def test_a_form_refuses_a_taken_email(fill, email):
    UserFactory(username="Kim", email="kim@kim.lt")
    UserFactory(username="Yan", email="Yan@Y.yy")
    UserFactory(username="Zoe", email="Zoé@z.zz")

    assert fill(email).errors == {"email": [TAKEN]}


def test_invite_form_cleans_the_email():
    form = InviteForm(user=_admin(), today=TODAY, data={"email": "New@New.com"})

    assert form.is_valid()
    assert form.cleaned_data == {"email": "New@New.com"}


@pytest.mark.parametrize(
    "email, message",
    [
        pytest.param("ann@ann.lt", OWN, id="same_as_admin_email"),
        pytest.param("ANN@ann.lt", OWN, id="same_as_admin_email_other_case"),
        pytest.param("ann@änn.lt", OWN, id="same_as_admin_email_accented"),
        pytest.param(
            EMAIL_255,
            "Įsitikinkite, kad reikšmė sudaryta iš nedaugiau kaip 254 ženklų "
            "(dabartinis ilgis 255).",
            id="email_longer_than_a_user_email",
        ),
        pytest.param("", "Šis laukas yra privalomas.", id="email_missing"),
    ],
)
def test_invite_form_refuses_an_email(email, message):
    assert _invite(email).errors == {"email": [message]}
