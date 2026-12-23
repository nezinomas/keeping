import pytest
from django.core.exceptions import ValidationError

from ..models import User
from .factories import UserFactory

pytestmark = pytest.mark.django_db


def _drink_type_errors(value):
    field = User._meta.get_field("drink_type")
    try:
        field.clean(value, UserFactory.build())
    except ValidationError as error:
        return error.messages
    return []


@pytest.mark.parametrize(
    "value, errors",
    [
        ("beer", []),
        ("wine", []),
        ("vodka", []),
        ("stdav", []),
        ("grog", ["Reikšmės 'grog' rinktis negalima."]),
    ],
    ids=["beer", "wine", "vodka", "stdav", "grog"],
)
def test_drink_type_takes_only_the_declared_types(value, errors):
    assert _drink_type_errors(value) == errors


def test_user_str():
    actual = UserFactory.build(username="jonas")

    assert str(actual) == "jonas"


def test_user_reversed(main_user):
    actual = User.objects.get(pk=main_user.pk)

    assert actual.journal == main_user.journal


def test_signup_with_long_username_gives_journal_a_valid_title():
    user = UserFactory(username="a" * 150, email="long@x.x")

    max_length = user.journal._meta.get_field("title").max_length

    user.journal.full_clean()
    assert len(user.journal.title) <= max_length


def test_selected_year_raises_for_a_user_with_no_year():
    with pytest.raises(ValueError, match="has no year"):
        UserFactory.build(year=None).selected_year()
