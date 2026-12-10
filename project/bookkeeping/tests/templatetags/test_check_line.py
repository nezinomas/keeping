import pytest

from ....core.tests.utils import render_cotton
from ..helper import FAILED_REFRESH, check_lines

FUNDS_SENTENCE = (
    "Likučiai atnaujinami patys, kai išsaugote įrašą. "
    "Spauskite, jei skaičiai atrodo neteisingi."
)
MISMATCH = {"state": "mismatch", "cash_flow": 800, "difference": 200}


# Fondai's line is quiet and says when to press, a check handed to it unread
@pytest.mark.parametrize(
    "source",
    [
        pytest.param('<c-check-line tab="savings" />', id="no-check"),
        pytest.param(
            '<c-check-line tab="savings" :check="check" />',
            id="a-mismatch-handed",
        ),
    ],
)
def test_fondai_s_check_line_reads_no_check(source):
    content = render_cotton(source, check=MISMATCH)

    assert [line[:2] for line in check_lines(content)] == [
        (("check-line--quiet",), FUNDS_SENTENCE)
    ]


# a failed refresh's line is quiet and says so, a mismatch handed to it unread
def test_a_failed_check_line_is_quiet_whatever_its_cash_flow_check():
    content = render_cotton(
        '<c-check-line tab="accounts" :check="check" failed="1" />', check=MISMATCH
    )

    assert [line[:2] for line in check_lines(content)] == [
        (("check-line--quiet",), FAILED_REFRESH)
    ]
