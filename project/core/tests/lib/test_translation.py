import pytest

from ...lib.translation import month_name


@pytest.mark.parametrize("month", [0, 13, None])
def test_month_name_of_no_month_raises(month):
    with pytest.raises(ValueError, match=f"{month} is no month"):
        month_name(month)
