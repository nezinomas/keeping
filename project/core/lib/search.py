import argparse
import re
from datetime import MAXYEAR, MINYEAR
from functools import reduce
from operator import and_, or_

from django.db.models import Q

DROPPED_MARK = r"[^\w. -]"

DATE = re.compile(
    r"""
    (?<!\d)(?<!\d{4}[.-])  # not inside a run, nor the 2000 of 1999-2000
    (\d{4})
    (?!\d(?!\d))            # 19999
    (?![.-]?\d{3})          # 1999123, 1999-123
    -?\.?(\d{0,2})
    """,
    re.VERBOSE,
)


def _empty_search():
    return {"category": [], "year": 0, "month": 0, "remark": []}


def parse_search(search_str):
    """The fields, and how terms combine: flags by `and_`, plain words by `or_`."""
    _str = _sanitize_search_str(search_str)

    try:
        search_dict = _parse_search_with_args(_str)
        combine = and_
    except NotFlagsError:
        # before the marks go, or 1999/9 would be read as 19999
        dashed = re.sub(rf"(?<=\d){DROPPED_MARK}+(?=\d)", "-", search_str)
        search_dict = _parse_search_no_args(_sanitize_search_str(dashed))
        combine = or_

    return _filter_short_search_words(search_dict), combine


def _sanitize_search_str(search_str):
    # a flag written with U+2011 (‑), as the old search help wrote them, is a flag
    search_str = search_str.replace("\u2011", "-")
    return re.sub(DROPPED_MARK, "", search_str)


def _parse_search_no_args(search_str):
    rtn = _empty_search()

    if match := DATE.search(search_str):
        rtn["year"] = int(match[1])
        rtn["month"] = int(match[2] or 0)

    words = [
        word for word in search_str.split() if not any(char.isdigit() for char in word)
    ]
    rtn["category"] = words
    rtn["remark"] = words

    return rtn


class NotFlagsError(ValueError):
    """The search text is plain words, not flags."""


class FlagsParser(argparse.ArgumentParser):
    def error(self, message):
        raise NotFlagsError(message)


def _parse_search_with_args(search_str):
    parser = FlagsParser(add_help=False)
    parser.add_argument("-category", "-c", type=str, nargs="+")
    parser.add_argument("-year", "-y", type=int)
    parser.add_argument("-month", "-m", type=int)
    parser.add_argument("-remark", "-r", type=str, nargs="+")
    parser.set_defaults(**_empty_search())

    return vars(parser.parse_args(search_str.split()))


def _filter_short_search_words(search_dict):
    for key in ["category", "remark"]:
        search_dict[key] = [word for word in search_dict[key] if len(word) > 2]

    return search_dict


def generic_search(query, search_str, category_list, date_field="date"):
    search_dict, combine = parse_search(search_str)

    if not any(search_dict.values()):
        return query.none()

    query = _apply_date_filters(query, search_dict, date_field)

    combined_filters = _build_category_filters(search_dict, category_list)
    combined_filters += _build_remark_filters(search_dict)

    if combined_filters:
        query = query.filter(reduce(combine, combined_filters))

    return query.order_by(f"-{date_field}", "-pk")


def _apply_date_filters(query, search_dict, date_field):
    year = search_dict["year"]
    # no date has this year, and Django raises on filtering by it
    if year and not MINYEAR <= year <= MAXYEAR:
        return query.none()

    for key in ["year", "month"]:
        if not search_dict[key]:
            continue
        query = query.filter(**{f"{date_field}__{key}": search_dict[key]})
    return query


def _build_category_filters(search_dict, category_list):
    return [
        reduce(
            or_,
            (
                Q(**{f"{category}__icontains": search_word})
                for category in category_list
            ),
        )
        for search_word in search_dict["category"]
    ]


def _build_remark_filters(search_dict):
    return [Q(remark__icontains=search_word) for search_word in search_dict["remark"]]
