from ...services.detailed.shares import with_subtitles


def _table(title, cents):
    return {"title": title, "total": {"total_col": cents}}


def test_with_subtitles_keeps_the_tables_untouched():
    tables = [_table("A", 100)]

    with_subtitles(tables)

    assert tables == [_table("A", 100)]
