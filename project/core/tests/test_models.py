import pytest
from django.apps import apps
from django.core.exceptions import ValidationError

from ..models import TitleAbstract
from .factories import OwnedTitleDummyFactory, TitleDummyFactory
from .utils import (
    NO_LATIN_LETTER_OR_DIGIT,
    TITLE_CHARACTERS,
    slug_taken,
    too_long,
    too_short,
)

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "title",
    [
        "Car Insurance",
        "abc",
        "a" * 100,
        "Lietuviškas įrašas",
        "Plan-A",
        "Test_123",
        "Test.Other",
    ],
)
def test_title_abstract_valid(title):
    TitleDummyFactory(title=title).full_clean()


@pytest.mark.parametrize(
    "title, message",
    [
        pytest.param("a", too_short(3, 1), id="too_short_1"),
        pytest.param("ab", too_short(3, 2), id="too_short_2"),
        pytest.param(
            "a" * 101,
            too_long(100, 101),
            id="too_long",
        ),
        pytest.param("Drop * table", TITLE_CHARACTERS, id="invalid_space_star"),
        pytest.param("My@Plan", TITLE_CHARACTERS, id="invalid_at"),
        pytest.param(
            "<script>alert('x')</script>", TITLE_CHARACTERS, id="invalid_tags"
        ),
        pytest.param("Insurance/Home", TITLE_CHARACTERS, id="invalid_slash"),
        pytest.param("Newline\nBreak", TITLE_CHARACTERS, id="invalid_newline"),
        pytest.param("", "Lauką privaloma užpildyti.", id="blank"),
        pytest.param(None, "Šis laukas negali būti null.", id="null"),
    ],
)
def test_title_abstract_invalid(title, message):
    dummy = TitleDummyFactory.build(title=title)

    with pytest.raises(ValidationError) as exc:
        dummy.full_clean()

    assert exc.value.message_dict == {"title": [message]}


@pytest.mark.parametrize(
    "title",
    ["...", "---", "___", "Мясо"],
    ids=["dots", "dashes", "underscores", "cyrillic"],
)
def test_title_abstract_empty_slug(title):
    dummy = TitleDummyFactory.build(title=title)

    with pytest.raises(ValidationError) as exc:
        dummy.full_clean()

    assert exc.value.message_dict == {"title": [NO_LATIN_LETTER_OR_DIGIT]}


@pytest.mark.parametrize(
    "title, message",
    [("Bustas", slug_taken("Būstas")), ("Būstas", "„Būstas“ jau yra.")],
    ids=["slug_taken", "identical_title"],
)
def test_title_abstract_refuses_a_title_its_owner_holds(title, message):
    existing = OwnedTitleDummyFactory(title="Būstas")
    dummy = OwnedTitleDummyFactory.build(owner=existing.owner, title=title)

    with pytest.raises(ValidationError) as exc:
        dummy.full_clean()

    assert exc.value.message_dict == {"title": [message]}


def test_title_abstract_same_slug_two_owners():
    OwnedTitleDummyFactory(title="Būstas")
    dummy = OwnedTitleDummyFactory.build(owner=TitleDummyFactory(), title="Bustas")

    dummy.full_clean()


def test_title_abstract_slug_own_title_is_valid():
    dummy = OwnedTitleDummyFactory(title="Būstas")

    dummy.full_clean()


def test_title_abstract_slug_case_change_is_valid():
    dummy = OwnedTitleDummyFactory(title="Bustas")
    dummy.title = "BUSTAS"

    dummy.full_clean()


def test_title_abstract_without_owner_is_not_checked():
    TitleDummyFactory(title="Būstas")

    TitleDummyFactory.build(title="Bustas").full_clean()


@pytest.mark.parametrize(
    "model",
    [model for model in apps.get_models() if issubclass(model, TitleAbstract)],
    ids=lambda model: model.__name__,
)
def test_title_abstract_slug_column_holds_its_title(model):
    title = model._meta.get_field("title")
    slug = model._meta.get_field("slug")

    assert slug.max_length >= title.max_length
