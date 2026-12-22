import pytest

from ...services.detailed.shares import with_subtitles


def _table(title, cents):
    return {"title": title, "total": {"total_col": cents}}


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        (250, 750, ["25% metų sumos", "75% metų sumos"]),
        (1, 9999, ["< 1% metų sumos", "> 99% metų sumos"]),
    ],
    ids=["of_every_type_total", "never_nothing_or_the_whole"],
)
def test_a_subtitle_is_its_share_of_every_type_total(a, b, expected):
    tables = [_table("A", a), _table("B", b)]

    assert [t["subtitle"] for t in with_subtitles(tables)] == expected


def test_with_subtitles_keeps_the_tables_untouched():
    tables = [_table("A", 100)]

    with_subtitles(tables)

    assert tables == [_table("A", 100)]
