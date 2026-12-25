import pytest

from ...templatetags import get_item


@pytest.mark.parametrize(
    "dictionary, key, expect",
    [
        ({"x": "val"}, "x", "val"),
        ({"x": "val"}, "y", 0.0),
        (None, "y", 0),
        ({}, "y", 0),
    ],
)
def test_get_item(dictionary, key, expect):
    assert get_item.get_item(dictionary, key) == expect
