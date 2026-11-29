import pytest

from ...templatetags.required import required


def _outcome(value):
    """What the filter hands back, or its error's text, so a raise reads as a value."""
    try:
        return required(value, "url")
    except ValueError as error:
        return str(error)


@pytest.mark.parametrize(
    "value, outcome",
    [
        pytest.param("/url/", "/url/", id="given"),
        pytest.param("", "the template value url is empty", id="empty"),
    ],
)
def test_required_hands_back_a_value_or_names_its_absence(value, outcome):
    assert _outcome(value) == outcome
