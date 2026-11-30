from datetime import date

import pytest
from django.db import IntegrityError

from ..models import Count, CountType
from ..services.model_services import CountModelService, CountTypeModelService
from .factories import CountFactory, CountTypeFactory

pytestmark = pytest.mark.django_db


@pytest.fixture(name="counters")
def fixture_counters(second_user):
    kava = CountTypeFactory(title="Kava")
    CountFactory(date=date(1999, 1, 1), quantity=1.0, count_type=kava)
    CountFactory(date=date(1999, 1, 1), quantity=1.5, count_type=kava)
    CountFactory(date=date(1999, 2, 1), quantity=2.0, count_type=kava)
    CountFactory(date=date(1999, 2, 1), quantity=1.0, count_type=kava)
    CountFactory(date=date(1998, 1, 1), quantity=4.0, count_type=kava)

    CountFactory(
        date=date(1999, 1, 1), quantity=1, count_type=CountTypeFactory(title="Zzz")
    )

    CountFactory(
        date=date(1999, 2, 1),
        quantity=100.0,
        count_type=CountTypeFactory(title="Kava", user=second_user),
        user=second_user,
    )


@pytest.fixture(name="records")
def fixture_records(second_user):
    kava = CountTypeFactory(title="Kava")

    records = {
        "kava_1999": CountFactory(date=date(1999, 1, 2), count_type=kava),
        "kava_1998": CountFactory(date=date(1998, 5, 6), count_type=kava),
        "arbata_1999": CountFactory(
            date=date(1999, 3, 4), count_type=CountTypeFactory(title="Arbata")
        ),
    }
    CountFactory(
        date=date(1999, 2, 3),
        count_type=CountTypeFactory(title="Kava", user=second_user),
        user=second_user,
    )

    return records


@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            lambda service: service.objects,
            ["arbata_1999", "kava_1999", "kava_1998"],
            id="objects",
        ),
        pytest.param(
            lambda service: service.items(),
            ["arbata_1999", "kava_1999", "kava_1998"],
            id="items",
        ),
        pytest.param(
            lambda service: service.items(slug="kava"),
            ["kava_1999", "kava_1998"],
            id="items_of_a_counter",
        ),
        pytest.param(
            lambda service: service.year(1999),
            ["arbata_1999", "kava_1999"],
            id="year",
        ),
        pytest.param(
            lambda service: service.year(1999, slug="kava"),
            ["kava_1999"],
            id="year_of_a_counter",
        ),
    ],
)
def test_count_service_reads_the_users_own_records_latest_first(
    main_user, records, read, expected
):
    actual = read(CountModelService(main_user))

    assert list(actual) == [records[name] for name in expected]


@pytest.mark.parametrize(
    "quantity, expected",
    [
        pytest.param(0.5, "2001-02-03: 0.5", id="float"),
        pytest.param(5, "2001-02-03: 5.0", id="int"),
    ],
)
def test_count_quantity(quantity, expected):
    p = CountFactory(date=date(2001, 2, 3), quantity=quantity)

    p.full_clean()

    assert str(p) == expected


@pytest.mark.parametrize(
    "month, expected",
    [
        pytest.param(0, [(date(1999, 1, 1), 2.5), (date(1999, 2, 1), 3.0)], id="year"),
        pytest.param(1, [(date(1999, 1, 1), 2.5)], id="january"),
    ],
)
def test_count_days_quantity_sum(main_user, counters, month, expected):
    actual = CountModelService(main_user).sum_by_day(1999, slug="kava", month=month)

    assert [(row["date"], row["qty"]) for row in actual] == expected


@pytest.mark.parametrize(
    "title",
    [
        pytest.param("Būstas", id="same_title"),
        pytest.param("Bustas", id="same_slug"),
    ],
)
def test_a_counters_slug_is_unique_per_user(main_user, title):
    CountTypeFactory(title="Būstas", user=main_user)

    # SQLite names the constraint's columns, not counts_counttype_unique_slug
    with pytest.raises(
        IntegrityError,
        match=r"^UNIQUE constraint failed: counts_counttype\.user_id, "
        r"counts_counttype\.slug$",
    ):
        CountType.objects.create(title=title, user=main_user)


def test_two_users_may_share_a_counters_slug(main_user, second_user):
    CountType.objects.create(title="Būstas", user=main_user)
    CountType.objects.create(title="Būstas", user=second_user)

    assert list(CountType.objects.order_by("user").values_list("user", "slug")) == [
        (main_user.pk, "bustas"),
        (second_user.pk, "bustas"),
    ]


@pytest.mark.parametrize(
    "read",
    [
        pytest.param(lambda service: service.objects, id="objects"),
        pytest.param(lambda service: service.items(), id="items"),
    ],
)
def test_the_counters_service_reads_the_users_own_counters(
    main_user, second_user, read
):
    mine = CountTypeFactory(title="X1")
    CountTypeFactory(title="X2", user=second_user)

    actual = read(CountTypeModelService(main_user))

    assert list(actual) == [mine]


def _rename(counter):
    counter.title = "X2"
    counter.save()


@pytest.mark.parametrize(
    "act, expected",
    [
        pytest.param(
            _rename, [("main", "X2", "x2"), ("second", "X1", "x1")], id="rename"
        ),
        pytest.param(CountType.delete, [("second", "X1", "x1")], id="delete"),
    ],
)
def test_a_counters_rename_or_delete_reaches_only_its_own_records(
    main_user, second_user, act, expected
):
    users = {main_user.pk: "main", second_user.pk: "second"}
    mine = CountTypeFactory(title="X1")
    theirs = CountTypeFactory(title="X1", user=second_user)
    CountFactory(count_type=mine)
    CountFactory(count_type=theirs, user=second_user)

    act(mine)

    assert [
        (users[user], title, slug)
        for user, title, slug in Count.objects.order_by("user").values_list(
            "user", "count_type__title", "count_type__slug"
        )
    ] == expected
