from operator import and_, or_

import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from ...lib import search

NOTHING = {"category": [], "year": 0, "month": 0, "remark": []}

# a word never starts with a dash, or it would be read as a flag
WORD = st.from_regex(r"[a-z_][a-z_.-]{0,5}", fullmatch=True)
WORDS = st.lists(WORD, min_size=1, max_size=4)
DATE_TOKEN_PARTS = st.tuples(
    st.integers(1000, 9999),
    st.none() | st.integers(1, 12),
    st.sampled_from([".", "-"]),
    st.none() | st.integers(1, 28),
).map(lambda d: (d[0], d[1], d[2], d[3] if d[1] else None))


# the escaped ones: a backslash, a tab, a no-break space, the figure, en and em dash,
# the minus sign
DROPPED_MARKS = [
    *"/,:;'\\\t\u00a0\u2012\u2013\u2014\u2212",
    "//",
    ",/",
    "-,",
    ",-",
]


def long_enough(words):
    return [word for word in words if len(word) > 2]


def date_token(year, month, separator, day):
    token = f"{year}"
    if month:
        token += f"{separator}{month:02d}"
    if day:
        token += f"{separator}{day:02d}"
    return token


@pytest.mark.parametrize(
    "search_str, expect, combine",
    [
        pytest.param(
            "~!@#$%^&*()_+-=[]{}|;:,./<>?\\ x1",
            {**NOTHING, "category": ["_-."], "remark": ["_-."]},
            or_,
            id="symbols_removed",
        ),
        pytest.param(
            "-r ab1~! c!d2",
            {**NOTHING, "remark": ["ab1", "cd2"]},
            and_,
            id="digits_and_spaces_kept",
        ),
        pytest.param("-h", NOTHING, or_, id="help_flag_is_a_plain_word"),
        # the old search help wrote flags with U+2011, so a copied one is a flag (Q261)
        pytest.param(
            "\u2011c kuras \u2011r dovana \u2011y 2026 \u2011m 3",
            {"category": ["kuras"], "year": 2026, "month": 3, "remark": ["dovana"]},
            and_,
            id="non_breaking_hyphen_is_a_flags_hyphen",
        ),
        pytest.param(
            "-c kuras -y 1,999 -m 1/2",
            {**NOTHING, "category": ["kuras"], "year": 1999, "month": 12},
            and_,
            id="a_flags_number_drops_its_marks",
        ),
    ],
)
def test_parse_search_keeps_word_characters_only(search_str, expect, combine, capsys):
    assert search.parse_search(search_str) == (expect, combine)
    assert capsys.readouterr().out == ""


FLAG_NAMES = {
    "category": ("-c", "-category"),
    "year": ("-y", "-year"),
    "month": ("-m", "-month"),
    "remark": ("-r", "-remark"),
}


@settings(max_examples=20)
@given(
    category=st.none() | WORDS,
    year=st.none() | st.integers(0, 9999),
    month=st.none() | st.integers(0, 99),
    remark=st.none() | WORDS,
    long_names=st.booleans(),
)
@example(category=None, year=None, month=None, remark=None, long_names=False)
@example(category=["x"], year=None, month=None, remark=None, long_names=False)
@example(category=["xxx"], year=None, month=None, remark=None, long_names=False)
@example(category=["x"], year=None, month=None, remark=None, long_names=True)
@example(category=["xxx"], year=None, month=None, remark=None, long_names=True)
@example(category=["x", "y"], year=None, month=None, remark=None, long_names=False)
@example(category=["xxx", "yyy"], year=None, month=None, remark=None, long_names=False)
@example(category=None, year=1, month=None, remark=None, long_names=False)
@example(category=None, year=1, month=None, remark=None, long_names=True)
@example(category=None, year=None, month=1, remark=None, long_names=False)
@example(category=None, year=None, month=1, remark=None, long_names=True)
@example(category=None, year=None, month=None, remark=["xxx", "yyy"], long_names=False)
@example(category=None, year=None, month=None, remark=["xxx"], long_names=True)
@example(category=["x"], year=1, month=2, remark=["xxx"], long_names=False)
@example(category=["xxx"], year=1, month=2, remark=["xxx"], long_names=False)
@example(category=["x", "y"], year=1, month=2, remark=["xxx"], long_names=True)
@example(category=["xxx", "yyy"], year=1, month=2, remark=["xxx"], long_names=True)
@example(
    category=["xx", "yyy"], year=2000, month=1, remark=["xx", "yyy"], long_names=False
)
@example(
    category=["xxx", "yyy"],
    year=2000,
    month=1,
    remark=["xxx", "yyy"],
    long_names=False,
)
@example(category=["xxx", "yyy"], year=2000, month=1, remark=None, long_names=False)
@example(category=None, year=2000, month=1, remark=["xxx", "yyy"], long_names=False)
def test_parse_search_with_args(category, year, month, remark, long_names):
    given_ = {"category": category, "year": year, "month": month, "remark": remark}
    text = " ".join(
        f"{FLAG_NAMES[key][long_names]} "
        + (" ".join(value) if isinstance(value, list) else str(value))
        for key, value in given_.items()
        if value is not None
    )
    expect = NOTHING | {
        key: long_enough(value) if isinstance(value, list) else value
        for key, value in given_.items()
        if value is not None
    }

    assert search.parse_search(text) == (expect, and_)


@settings(max_examples=20)
@given(
    before=st.lists(WORD, max_size=3),
    after=st.lists(WORD, max_size=3),
    first=st.none() | DATE_TOKEN_PARTS,
    later=st.none() | DATE_TOKEN_PARTS,
)
@example(before=["xxx"], after=[], first=None, later=None)
@example(before=["xxx", "yyy"], after=[], first=None, later=None)
@example(before=["xxx"], after=[], first=(1111, None, ".", None), later=None)
@example(before=[], after=[], first=(2000, None, ".", None), later=None)
@example(before=[], after=[], first=(2000, 1, ".", None), later=None)
@example(before=[], after=[], first=(2000, 1, ".", 2), later=None)
@example(before=[], after=[], first=(2000, 1, "-", None), later=None)
@example(before=[], after=[], first=(2000, 1, "-", 2), later=None)
@example(before=["xxx"], after=["yyy"], first=(2000, 1, "-", 2), later=None)
@example(before=["xxx"], after=["yyy"], first=(2000, 1, ".", 2), later=None)
@example(
    before=["xxx"], after=["yyy"], first=(2000, 1, ".", 2), later=(1111, 11, ".", None)
)
@example(before=["type_a"], after=[], first=None, later=None)
@example(before=["type-a"], after=[], first=None, later=None)
@example(before=["type.a"], after=[], first=None, later=None)
@example(
    before=["type.a"], after=[], first=(2000, 1, ".", None), later=(3000, 2, ".", None)
)
@example(before=["ab", "abc"], after=[], first=None, later=None)
@example(before=["ab"], after=[], first=(2000, 1, ".", None), later=None)
def test_parse_search_no_args(before, after, first, later):
    dates = [date_token(*d) for d in (first, later) if d]
    assume(before + after + dates)
    text = " ".join(before + dates[:1] + after + dates[1:])
    words = long_enough(before + after)
    year, month, *_ = first or later or (0, 0)
    expect = {"category": words, "year": year, "month": month or 0, "remark": words}

    assert search.parse_search(text) == (expect, or_)


@settings(max_examples=20)
@given(
    token=st.from_regex(
        r"[0-9]{5}|[0-9]{7,9}|[0-9]{4}[-./,:\u2013][0-9]{3,6}", fullmatch=True
    )
)
@example(token="19999")
@example(token="1999123")
@example(token="19990905")
@example(token="1999-123")
@example(token="1999-2000")
@example(token="1999.123")
@example(token="1999.2000")
@example(token="1999:123")
@example(token="1999\u20132000")
def test_parse_search_reads_no_date_from_a_longer_run(token):
    assert search.parse_search(token) == (NOTHING, or_)


@settings(max_examples=20)
@given(
    year=st.integers(1000, 9999),
    separator=st.sampled_from(["", "-", ".", *DROPPED_MARKS]),
    month=st.sampled_from(["1", "9", "01", "09", "10", "12"]),
    day=st.sampled_from(["", "5", "05", "31"]),
)
@example(year=1999, separator="", month="09", day="")
@example(year=1999, separator=".", month="9", day="")
@example(year=1999, separator="-", month="09", day="05")
@example(year=1999, separator="/", month="9", day="")
@example(year=1999, separator=",", month="9", day="")
@example(year=1999, separator="/", month="09", day="05")
@example(year=1999, separator=":", month="9", day="")
@example(year=1999, separator="\\", month="9", day="")
@example(year=1999, separator="\u2013", month="9", day="")
@example(year=1999, separator="\u2013", month="09", day="05")
@example(year=1999, separator="//", month="9", day="")
# a mark beside a dash is no second dash
@example(year=1999, separator="-,", month="9", day="")
@example(year=1999, separator=",-", month="9", day="")
def test_parse_search_reads_a_date_beside_a_word(year, separator, month, day):
    # with no separator only 199909 is a date, not 19999 nor 19990905
    assume(separator or (len(month) == 2 and not day))
    token = separator.join(part for part in (str(year), month, day) if part)
    expect = {
        "category": ["kuras"],
        "year": year,
        "month": int(month),
        "remark": ["kuras"],
    }

    assert search.parse_search(f"kuras {token}") == (expect, or_)


@pytest.mark.parametrize(
    "search_str, year, month",
    [
        pytest.param("19999 2005-03", 2005, 3, id="after_a_number"),
        pytest.param("05-09-1999", 1999, 0, id="after_its_day"),
        pytest.param("1999--2000", 1999, 0, id="before_two_separators"),
        pytest.param("1999 9", 1999, 0, id="before_a_space"),
        pytest.param("1999_9", 1999, 0, id="before_an_underscore"),
    ],
)
def test_parse_search_reads_a_date_beside_other_digits(search_str, year, month):
    expect = NOTHING | {"year": year, "month": month}

    assert search.parse_search(search_str) == (expect, or_)
