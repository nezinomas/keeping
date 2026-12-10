import pytest

from ....core.tests.utils import render_cotton
from ..helper import check_lines

FUNDS_SENTENCE = (
    "Likučiai atnaujinami patys, kai išsaugote įrašą. "
    "Spauskite, jei skaičiai atrodo neteisingi."
)
MISMATCH = {"state": "mismatch", "cash_flow": 800, "difference": 200}


# Fondai's line is quiet and says when to press, a check handed to it unread
@pytest.mark.parametrize(
    "source",
    [
        pytest.param('<c-check-line tab="funds" button_id="b" />', id="no-check"),
        pytest.param(
            '<c-check-line tab="funds" :check="check" button_id="b" />',
            id="a-mismatch-handed",
        ),
    ],
)
def test_fondai_s_check_line_reads_no_check(source):
    content = render_cotton(source, check=MISMATCH)

    assert [line[:2] for line in check_lines(content)] == [
        (("check-line--quiet",), FUNDS_SENTENCE)
    ]
