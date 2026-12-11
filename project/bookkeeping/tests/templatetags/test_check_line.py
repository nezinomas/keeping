import pytest

from ....core.tests.utils import render_cotton
from ..helper import FAILED_REFRESH, FUNDS_SENTENCE, QUIET, check_lines

MISMATCH = {"state": "mismatch", "cash_flow": 800, "difference": 200}


# a line that reads no check is quiet, a mismatch handed to it unread: Fondai's says
# when to press, a failed refresh's says it failed
@pytest.mark.parametrize(
    ("source", "sentence"),
    [
        pytest.param('<c-check-line tab="savings" />', FUNDS_SENTENCE, id="no-check"),
        pytest.param(
            '<c-check-line tab="savings" :check="check" />',
            FUNDS_SENTENCE,
            id="a-mismatch-handed",
        ),
        pytest.param(
            '<c-check-line tab="accounts" :check="check" failed="1" />',
            FAILED_REFRESH,
            id="a-failed-refresh",
        ),
    ],
)
def test_a_check_line_that_reads_no_check_is_quiet(source, sentence):
    content = render_cotton(source, check=MISMATCH)

    assert [line[:2] for line in check_lines(content)] == [(QUIET, sentence)]
