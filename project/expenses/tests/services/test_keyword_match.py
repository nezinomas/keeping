import pytest

from ...keywords import normalise_keyword
from ...services.keyword_match import KeywordMatcher, Match, NoMatch
from ..factories import ExpenseNameFactory, ExpenseTypeFactory


class FakeKeyword:
    def __init__(self, keyword, expense_name):
        self.keyword = keyword
        self.expense_name = expense_name


def test_normalise_keyword_strips_and_casefolds():
    assert normalise_keyword("  Jogurt ") == "jogurt"


def test_no_match_initial_is_empty():
    assert NoMatch().initial() == {}


def test_match_initial_holds_type_name_keyword():
    expense_type = ExpenseTypeFactory.build(title="Maistas")
    expense_name = ExpenseNameFactory.build(
        title="Pieno produktai", parent=expense_type
    )

    match = Match(keyword="jogurt", expense_name=expense_name)

    assert match.initial() == {
        "expense_type": expense_type,
        "expense_name": expense_name,
        "keyword": "jogurt",
    }


def test_keyword_matches_substring_ignoring_case():
    keywords = [FakeKeyword("jogurt", "Pieno produktai")]

    match = KeywordMatcher.match("Natūralus JOGURTAS VILVI", keywords)

    assert match == Match(keyword="jogurt", expense_name="Pieno produktai")


@pytest.mark.parametrize(
    "title, keywords, expected",
    [
        pytest.param(
            "Varškės užtepėlė su ...",
            [FakeKeyword("varšk", "A"), FakeKeyword("varškės užtep", "B")],
            Match(keyword="varškės užtep", expense_name="B"),
            id="longest_keyword_wins",
        ),
        pytest.param(
            "Natūralus VILVI jogurtas VILVI, 6 % rieb., 350 g",
            [FakeKeyword("jogur", "A"), FakeKeyword("vilvi", "B")],
            Match(keyword="vilvi", expense_name="B"),
            id="equal_length_earliest_in_title_wins",
        ),
        pytest.param(
            "Natūralus VILVI jogurtas",
            [FakeKeyword("vilvi", "A"), FakeKeyword("jogurt", "B")],
            Match(keyword="jogurt", expense_name="B"),
            id="longest_wins_over_an_earlier_one",
        ),
    ],
)
def test_best_keyword_is_the_longest_then_the_earliest_in_the_title(
    title, keywords, expected
):
    match = KeywordMatcher.match(title, keywords)

    assert match == expected


def test_diacritics_must_agree():
    keywords = [FakeKeyword("varsk", "A")]

    match = KeywordMatcher.match("Varškės užtepėlė", keywords)

    assert isinstance(match, NoMatch)


def test_no_keywords_returns_no_match():
    match = KeywordMatcher.match("Bananai, nuo 20 cm, 1 kg", [])

    assert isinstance(match, NoMatch)
