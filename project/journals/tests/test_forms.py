import json
import re
from datetime import date

import pytest

from ...core.tests.utils import (
    EXPANDS,
    NO_LATIN_LETTER_OR_DIGIT,
    OPTIONS,
    TITLE_CHARACTERS,
    not_a_choice,
    too_long,
    too_short,
)
from ...expenses.models import ExpenseType
from ...expenses.tests.factories import ExpenseTypeFactory
from ...journals.models import Journal
from ..forms import SettingsForm
from .factories import JournalFactory
from .helpers import set_journal_lang

TODAY = date(1999, 2, 2)

NOT_A_LANGUAGE = not_a_choice("x")
# the two fields every save posts
SITE = {"lang": "lt", "title": "Mine"}

pytestmark = pytest.mark.django_db


UNNECESSARY_TYPE = re.compile(
    r'<input type="checkbox" name="choices" value="\d+" id="[^"]*"( checked)?>'
    r"\s*([^<]*)</label>"
)
UNNECESSARY_SAVINGS = re.compile(
    r'<input type="checkbox" name="savings" id="id_savings"( checked)?>'
)


def _ticks(form):
    """Each expense type's (title, ticked), and whether savings is ticked."""
    types = [(title, bool(ticked)) for ticked, title in UNNECESSARY_TYPE.findall(form)]
    return types, bool(UNNECESSARY_SAVINGS.search(form)[1])


def _tick_both_types(journal, types):
    journal.unnecessary_expenses = json.dumps([t.pk for t in types])


def _bad_json(journal, types):
    journal.unnecessary_expenses = "None"


def _tick_savings(journal, types):
    journal.unnecessary_savings = True


def _tick_nothing(journal, types):
    pass


@pytest.mark.parametrize(
    "journal_set, expected",
    [
        pytest.param(
            _tick_nothing,
            ([("X", False), ("Y", False)], False),
            id="none_ticked",
        ),
        pytest.param(
            _tick_both_types,
            ([("X", True), ("Y", True)], False),
            id="expenses_ticked",
        ),
        pytest.param(
            _bad_json,
            ([("X", False), ("Y", False)], False),
            id="bad_json",
        ),
        pytest.param(
            _tick_savings,
            ([("X", False), ("Y", False)], True),
            id="savings_ticked",
        ),
    ],
)
def test_settings_form_ticks_the_journals_choices(main_user, journal_set, expected):
    types = [ExpenseTypeFactory(title="X"), ExpenseTypeFactory(title="Y")]
    journal_set(main_user.journal, types)
    main_user.journal.save()

    form = SettingsForm(user=main_user, today=TODAY).as_p()

    assert _ticks(form) == expected


@pytest.mark.parametrize(
    "before, posted, expected",
    [
        pytest.param(([], False), ([0, 1], True), ([0, 1], True), id="checked_all"),
        pytest.param(([0, 1], True), ([], False), ([], False), id="checked_none"),
        pytest.param(([0], False), ([], False), ([], False), id="unchecked_expenses"),
    ],
)
def test_settings_form_saves_the_ticked_choices(main_user, before, posted, expected):
    types = [ExpenseTypeFactory(title="X"), ExpenseTypeFactory(title="Y")]
    ticked_before, savings_before = before
    posted_ticks, posted_savings = posted
    expected_ticks, expected_savings = expected
    main_user.journal.unnecessary_expenses = json.dumps(
        [types[i].pk for i in ticked_before]
    )
    main_user.journal.unnecessary_savings = savings_before
    main_user.journal.save()
    form = SettingsForm(
        user=main_user,
        today=TODAY,
        data=SITE
        | {
            "savings": posted_savings,
            "choices": {types[i].pk: True for i in posted_ticks},
        },
    )

    valid = form.is_valid()
    form.save()

    actual = Journal.objects.get(pk=main_user.journal.pk)
    assert (valid, actual.unnecessary_expenses, actual.unnecessary_savings) == (
        True,
        json.dumps([types[i].pk for i in expected_ticks]),
        expected_savings,
    )


def test_form_refuses_more_expenses_than_the_column_holds(main_user):
    journal = JournalFactory()
    types = ExpenseType.objects.bulk_create(
        ExpenseTypeFactory.build(journal=journal, title=f"T{i}", slug=f"t{i}")
        for i in range(100)
    )
    ticked = [expense_type.pk for expense_type in types]

    form = SettingsForm(
        user=main_user, today=TODAY, data=SITE | {"savings": True, "choices": ticked}
    )

    assert form.errors == {"choices": ["Pažymėta per daug išlaidų rūšių."]}


@pytest.mark.parametrize(
    "room, valid", [(0, True), (-1, False)], ids=["at_the_limit", "one_over"]
)
def test_form_takes_choices_up_to_the_column_length(
    main_user, monkeypatch, room, valid
):
    ticked = [ExpenseTypeFactory(title=f"T{i}").pk for i in range(3)]
    column = Journal._meta.get_field("unnecessary_expenses")
    monkeypatch.setattr(column, "max_length", len(json.dumps(ticked)) + room)

    form = SettingsForm(
        user=main_user, today=TODAY, data=SITE | {"savings": True, "choices": ticked}
    )

    assert form.is_valid() is valid


def test_settings_form_languages(main_user):
    form = SettingsForm(user=main_user, today=TODAY)

    assert OPTIONS.findall(str(form["lang"])) == [
        ("en", "", "Anglų"),
        ("lt", " selected", "Lietuvių"),
    ]


LANG_LABEL = '<label for="id_lang">Svetainės kalba:</label>'
TITLE_LABEL = '<label for="id_title">Svetainės pavadinimas:</label>'


def _unchanged(user):
    pass


def _titled_family(user):
    user.journal.title = "Family"
    user.journal.save()


@pytest.mark.parametrize(
    "journal_set, expected",
    [
        pytest.param(_unchanged, LANG_LABEL, id="lang_label"),
        pytest.param(_unchanged, '<select name="lang" id="id_lang">', id="lang_field"),
        pytest.param(_unchanged, TITLE_LABEL, id="title_label"),
        pytest.param(_unchanged, '<input type="text" name="title"', id="title_field"),
        pytest.param(
            lambda user: set_journal_lang(user, "en"),
            '<option value="en" selected>Anglų</option>',
            id="lang",
        ),
        pytest.param(
            _titled_family,
            '<input type="text" name="title" value="Family"',
            id="title",
        ),
    ],
)
def test_settings_form_draws_its_fields_on_the_journals_values(
    main_user, journal_set, expected
):
    journal_set(main_user)

    form = SettingsForm(user=main_user, today=TODAY).as_p()

    assert expected in form


def test_settings_form_save(main_user):
    form = SettingsForm(
        user=main_user, today=TODAY, data={"title": "zzz", "lang": "en"}
    )

    assert form.is_valid()

    form.save()

    actual = Journal.objects.get(pk=main_user.journal.pk)

    assert (actual.lang, actual.title) == ("en", "zzz")


@pytest.mark.parametrize(
    "title, lang, field, message",
    [
        pytest.param("...", "lt", "title", NO_LATIN_LETTER_OR_DIGIT, id="empty_slug"),
        pytest.param("Pienas ½ l", "lt", "title", EXPANDS, id="expanding_character"),
        pytest.param(
            "x" * 101, "en", "title", too_long(100, 101), id="too_long_says_so_once"
        ),
        pytest.param("x" * 255, "en", "title", too_long(100, 255), id="255_chars"),
        pytest.param("xx", "en", "title", too_short(3, 2), id="too_short"),
        pytest.param("My@Journal", "en", "title", TITLE_CHARACTERS, id="bad_char"),
        pytest.param("zzz", "x", "lang", NOT_A_LANGUAGE, id="lang_invalid"),
    ],
)
def test_settings_form_names_each_refusal(title, lang, field, message, main_user):
    form = SettingsForm(
        user=main_user, today=TODAY, data={"title": title, "lang": lang}
    )

    assert form.errors == {field: [message]}
