from datetime import date

import pytest
from django.db import IntegrityError, connection

from ...core.tests.utils import (
    INVALID_CHOICE,
    REQUIRED,
    TITLE_CHARACTERS,
    TOO_SHORT_OF_3,
    at_least,
    at_most,
    count_queries,
    too_long,
)
from ..forms import (
    CopyPlanForm,
    IncomePlanForm,
    NecessaryPlanForm,
    SavingPlanForm,
)
from ..tests.factories import (
    PLAN_KINDS,
    DayPlan,
    ExpensePlan,
    ExpensePlanFactory,
    ExpenseTypeFactory,
    IncomePlan,
    IncomePlanFactory,
    IncomeTypeFactory,
    NecessaryPlan,
    NecessaryPlanFactory,
    SavingPlan,
    SavingPlanFactory,
    SavingTypeFactory,
)

pytestmark = pytest.mark.django_db

TODAY = date(1999, 1, 1)

MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]


DUPLICATE_MESSAGES = {
    IncomePlan: "1999 metai su 'Mine'  jau turi tikslą.",
    ExpensePlan: "1999 metai su 'Mine'  jau turi tikslą.",
    SavingPlan: "1999 metai su 'Mine'  jau turi tikslą.",
    NecessaryPlan: "1999 metai su 'Mine ir Rent'  jau turi tikslą.",
    DayPlan: "1999 metai jau turi tikslą.",
}

NO_MONTH = "Reikia įvesti bent vieno mėnesio sumą."

# what the browser posts for months left empty
BLANK_MONTHS = dict.fromkeys(MONTHS, "")

YEARS_OUT_OF_RANGE = [
    pytest.param(1973, at_least(1974), id="1973"),
    pytest.param(2051, at_most(2050), id="2051"),
]

# each kind once per field two of its categories may differ in
CATEGORY_FIELDS = [
    pytest.param(kind, field, id=f"{kind.model.__name__}-{field}")
    for kind in PLAN_KINDS
    for field in kind.grouping
]


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_blank_data(main_user, kind):
    form = kind.form(user=main_user, today=TODAY, data={})

    assert form.errors == {field: [REQUIRED] for field in ("year", *kind.grouping)}


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_month_under_a_cent_is_refused(main_user, kind):
    types = {f: t.pk for f, t in _owned_types(kind, main_user.journal).items()}
    months = {**{m: -1.00 for m in MONTHS}, "january": 0}
    data = {"year": 1999, **kind.extra, **types, **months}

    form = kind.form(user=main_user, today=TODAY, data=data)

    assert form.errors == {month: [at_least("0.01")] for month in MONTHS}


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_a_new_plan_without_a_month_is_refused(main_user, kind):
    types = {f: t.pk for f, t in _owned_types(kind, main_user.journal).items()}
    data = {"year": 1999, **kind.extra, **types, **BLANK_MONTHS}

    form = kind.form(user=main_user, today=TODAY, data=data)

    assert form.errors == {"__all__": [NO_MONTH]}


def test_a_new_plan_of_december_alone_is_saved(main_user):
    income_type = IncomeTypeFactory()
    data = {**BLANK_MONTHS, "december": 2.5}

    form = IncomePlanForm(
        data={"year": 1999, "income_type": income_type.pk, **data},
        user=main_user,
        today=TODAY,
    )
    assert form.is_valid(), form.errors
    form.save()

    actual = IncomePlan.objects.values_list("year", "month", "price", "income_type")
    assert list(actual) == [(1999, 12, 250, income_type.pk)]


@pytest.mark.parametrize("year, message", YEARS_OUT_OF_RANGE)
@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_year_out_of_range_is_refused(main_user, kind, year, message):
    types = {f: t.pk for f, t in _owned_types(kind, main_user.journal).items()}
    data = {"year": year, **kind.extra, **types, "january": 1.5}

    form = kind.form(user=main_user, today=TODAY, data=data)

    assert form.errors == {"year": [message]}


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_duplicate_is_refused(main_user, kind):
    types = _owned_types(kind, main_user.journal)
    kind.factory(year=1999, journal=main_user.journal, **kind.extra, **types)
    pks = {f: t.pk for f, t in types.items()}

    form = kind.form(
        user=main_user,
        today=TODAY,
        data={"year": 1999, **kind.extra, **pks, "january": 666.00},
    )

    assert form.errors == {
        "__all__": [DUPLICATE_MESSAGES[kind.model]],
        **{field: [""] for field in ("year", *kind.grouping)},
    }


@pytest.mark.parametrize("kind, differs_in", CATEGORY_FIELDS)
def test_plan_another_grouping_is_not_a_duplicate(main_user, kind, differs_in):
    first, second = _two_categories(kind, main_user.journal, differs_in)
    kind.factory(year=1999, journal=main_user.journal, **first)

    form = kind.form(
        user=main_user,
        today=TODAY,
        data={
            "year": 1999,
            **_grouping_of(kind, kind.model(**second)),
            "january": 15.00,
        },
    )

    assert form.is_valid(), form.errors


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_of_another_year_is_not_a_duplicate(main_user, kind):
    grouping = {**kind.extra, **_owned_types(kind, main_user.journal)}
    plan = kind.factory(year=1998, journal=main_user.journal, **grouping)

    form = kind.form(
        user=main_user,
        today=TODAY,
        data={"year": 1999, **_grouping_of(kind, plan), "january": 15.00},
    )

    assert form.is_valid(), form.errors


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_save_converts_to_cents(main_user, kind):
    types = _owned_types(kind, main_user.journal)
    pks = {f: t.pk for f, t in types.items()}
    form = kind.form(
        data={"year": 1999, **kind.extra, **pks, "january": 0.01, "march": 2.5},
        user=main_user,
        today=TODAY,
    )

    assert form.is_valid()
    form.save()

    grouping = {**kind.extra, **pks}
    actual = kind.model.objects.order_by("month").values_list(
        "month", "price", "year", *grouping
    )

    assert list(actual) == [
        (1, 1, 1999, *grouping.values()),
        (3, 250, 1999, *grouping.values()),
    ]


def test_income_month_accepts_a_decimal_comma(main_user):
    income_type = IncomeTypeFactory()

    form = IncomePlanForm(
        data={"year": 1999, "income_type": income_type.pk, "january": "12,1"},
        user=main_user,
        today=TODAY,
    )

    assert form.is_valid(), form.errors
    form.save()

    assert IncomePlan.objects.get(month=1).price == 1210


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_loads_initial_and_converts_from_cents(main_user, kind):
    types = _owned_types(kind, main_user.journal)
    grouping = {**kind.extra, **types}
    plan_jan = kind.factory(
        year=1999, month=1, price=15_000, journal=main_user.journal, **grouping
    )
    kind.factory(
        year=1999, month=12, price=30_000, journal=main_user.journal, **grouping
    )
    kind.factory(year=1998, month=2, journal=main_user.journal, **grouping)

    form = kind.form(instance=plan_jan, user=main_user, today=TODAY)

    assert form.initial == {
        "year": 1999,
        **_grouping_of(kind, plan_jan),
        "january": 150.00,
        "december": 300.00,
    }


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_edit_locks_the_year_and_category(main_user, kind):
    instance = kind.factory(journal=main_user.journal)

    form = kind.form(instance=instance, user=main_user, today=TODAY)

    actual = {
        name: (field.disabled, field.widget.attrs.get("readonly", False))
        for name, field in form.fields.items()
    }
    assert actual == {
        **dict.fromkeys(("year", *kind.grouping), (True, True)),
        **dict.fromkeys(MONTHS, (False, False)),
    }


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_edit_rewrites_only_its_own_rows(main_user, second_user, kind):
    types = _owned_types(kind, main_user.journal)
    plans = {"journal": main_user.journal, **kind.extra, **types}
    plan_jan = kind.factory(year=2026, month=1, price=10000, **plans)
    kind.factory(year=2026, month=2, price=20000, **plans)
    kind.factory(year=2026, month=3, price=25000, **plans)
    for year, month in ((2025, 2), (2025, 4), (2027, 2), (2027, 4)):
        kind.factory(year=year, month=month, price=500, **plans)
    # my category on their rows: only the journal tells them apart
    for month in (2, 3, 4):
        kind.factory(
            **{**plans, "journal": second_user.journal},
            year=2026,
            month=month,
            price=700,
        )
    pks = {f: t.pk for f, t in types.items()}

    form = kind.form(
        data={
            "year": 2026,
            **kind.extra,
            **pks,
            "january": 150.00,
            "february": "",
            "march": 300.00,
            "april": 400.00,
        },
        instance=plan_jan,
        user=main_user,
        today=TODAY,
    )
    assert form.is_valid()
    form.save()

    mine, theirs = main_user.journal.pk, second_user.journal.pk
    actual = kind.model.objects.values_list("year", "month", "price", "journal")
    assert sorted(actual) == [
        (2025, 2, 500, mine),
        (2025, 4, 500, mine),
        (2026, 1, 15000, mine),
        (2026, 2, 700, theirs),
        (2026, 3, 700, theirs),
        (2026, 3, 30000, mine),
        (2026, 4, 700, theirs),
        (2026, 4, 40000, mine),
        (2027, 2, 500, mine),
        (2027, 4, 500, mine),
    ]


@pytest.mark.parametrize("kind, differs_in", CATEGORY_FIELDS)
def test_plan_form_prevents_cross_category_pollution(main_user, kind, differs_in):
    mine, other = _two_categories(kind, main_user.journal, differs_in)
    plans = {"year": 2026, "journal": main_user.journal}
    instance = kind.factory(month=1, price=100000, **plans, **mine)
    kind.factory(month=2, price=50000, **plans, **other)

    form = kind.form(user=main_user, today=TODAY, instance=instance)

    assert form.initial == {
        "year": 2026,
        **_grouping_of(kind, instance),
        "january": 1000.0,
    }


@pytest.mark.parametrize("kind, differs_in", CATEGORY_FIELDS)
def test_plan_save_leaves_another_category_alone(main_user, kind, differs_in):
    mine, other = _two_categories(kind, main_user.journal, differs_in)
    plans = {"year": 2026, "journal": main_user.journal}
    instance = kind.factory(month=1, price=10000, **plans, **mine)
    kind.factory(month=2, price=20000, **plans, **mine)
    kind.factory(month=2, price=50000, **plans, **other)
    kind.factory(month=3, price=70000, **plans, **other)
    my_category = _grouping_of(kind, instance)

    form = kind.form(
        data={
            "year": 2026,
            **my_category,
            "january": 150.00,
            "february": "",
            "march": 300.00,
        },
        instance=instance,
        user=main_user,
        today=TODAY,
    )
    assert form.is_valid(), form.errors
    form.save()

    mine_key = tuple(my_category.values())
    other_key = tuple(_grouping_of(kind, kind.model(**other)).values())
    actual = kind.model.objects.values_list(*kind.grouping, "month", "price")
    assert sorted(actual) == sorted(
        [
            (*mine_key, 1, 15000),
            (*mine_key, 3, 30000),
            (*other_key, 2, 50000),
            (*other_key, 3, 70000),
        ]
    )


def test_an_edit_that_empties_every_month_deletes_only_its_own_plan(main_user):
    rent, food = ExpenseTypeFactory(title="Rent"), ExpenseTypeFactory(title="Food")
    mine = {"year": 1999, "expense_type": rent, "title": "Mine"}
    january = NecessaryPlanFactory(**mine, month=1, price=100)
    NecessaryPlanFactory(**mine, month=12, price=200)
    NecessaryPlanFactory(**{**mine, "year": 1998}, month=1, price=300)
    NecessaryPlanFactory(**{**mine, "year": 2000}, month=1, price=400)
    NecessaryPlanFactory(**{**mine, "title": "Other"}, month=1, price=500)
    NecessaryPlanFactory(**{**mine, "expense_type": food}, month=1, price=600)

    data = {**mine, "expense_type": rent.pk, **BLANK_MONTHS}
    form = NecessaryPlanForm(data, instance=january, user=main_user, today=TODAY)
    assert form.is_valid(), form.errors
    form.save()

    actual = NecessaryPlan.objects.order_by("price").values_list(
        "year", "expense_type__title", "title", "month", "price"
    )
    assert list(actual) == [
        (1998, "Rent", "Mine", 1, 300),
        (2000, "Rent", "Mine", 1, 400),
        (1999, "Rent", "Other", 1, 500),
        (1999, "Food", "Mine", 1, 600),
    ]


def test_a_saving_plan_edit_saves_on_its_own_closed_fund(main_user):
    main_user.year = 1999
    own = SavingTypeFactory(title="Own", closed=1998)
    another = SavingTypeFactory(title="Another")
    plans = {"journal": main_user.journal, "year": 1999, "saving_type": own}
    january = SavingPlanFactory(month=1, price=10_000, **plans)
    SavingPlanFactory(month=2, price=20_000, **plans)

    form = SavingPlanForm(
        data={
            "year": 1999,
            "saving_type": another.pk,
            "january": 150.00,
            "february": "",
            "march": 300.00,
        },
        instance=january,
        user=main_user,
        today=TODAY,
    )
    assert form.is_valid(), form.errors
    form.save()

    actual = SavingPlan.objects.order_by("month").values_list(
        "saving_type__title", "year", "month", "price", "journal"
    )
    assert (list(form.fields["saving_type"].queryset), list(actual)) == (
        [own],
        [
            ("Own", 1999, 1, 15_000, main_user.journal.pk),
            ("Own", 1999, 3, 30_000, main_user.journal.pk),
        ],
    )


def test_a_new_saving_plan_takes_only_a_fund_open_in_the_selected_year(main_user):
    main_user.year = 1999
    closed = SavingTypeFactory(title="Closed", closed=1998)
    still_open = SavingTypeFactory(title="Open")

    # a year the Fund was open in, so its list alone refuses it
    form = SavingPlanForm(
        data={"year": 1998, "saving_type": closed.pk, "january": 1.5},
        user=main_user,
        today=TODAY,
    )

    assert (form.errors, list(form.fields["saving_type"].queryset)) == (
        {"saving_type": [INVALID_CHOICE]},
        [still_open],
    )


@pytest.mark.parametrize(
    "year, errors",
    [
        pytest.param(2001, {"saving_type": ["Fondas uždarytas 2000."]}, id="after_it"),
        pytest.param(2000, {}, id="its_close_year"),
    ],
)
def test_a_new_saving_plan_reads_its_fund_in_the_plan_year(main_user, year, errors):
    main_user.year = 1999
    fund = SavingTypeFactory(closed=2000)

    form = SavingPlanForm(
        data={"year": year, "saving_type": fund.pk, "january": 1.5},
        user=main_user,
        today=TODAY,
    )

    assert form.errors == errors


@pytest.mark.parametrize(
    "january, field, message",
    [
        pytest.param(0, "january", at_least("0.01"), id="zero"),
        pytest.param("", "__all__", NO_MONTH, id="none"),
    ],
)
def test_a_month_refusal_hides_the_duplicate_and_the_closed_fund(
    main_user, january, field, message
):
    main_user.year = 1999
    fund = SavingTypeFactory(closed=2000)
    SavingPlanFactory(journal=main_user.journal, year=2001, saving_type=fund)

    form = SavingPlanForm(
        data={"year": 2001, "saving_type": fund.pk, "january": january},
        user=main_user,
        today=TODAY,
    )

    assert form.errors == {field: [message]}


@pytest.mark.parametrize(
    "field, value, message",
    [
        pytest.param("year", 2051, at_most(2050), id="year"),
        pytest.param("title", "ab", TOO_SHORT_OF_3.format(2), id="title"),
    ],
)
def test_a_missing_month_is_named_beside_another_wrong_field(
    main_user, field, value, message
):
    data = {
        "title": "Rent",
        "expense_type": ExpenseTypeFactory().pk,
        "year": 1999,
        **BLANK_MONTHS,
        field: value,
    }

    form = NecessaryPlanForm(data=data, user=main_user, today=TODAY)

    assert form.errors == {"__all__": [NO_MONTH], field: [message]}


@pytest.mark.parametrize(
    "title, errors",
    [
        pytest.param("Mašinos įmoka-2026_A", {}, id="valid"),
        pytest.param("ab", {"title": [TOO_SHORT_OF_3.format(2)]}, id="too_short"),
        pytest.param("a" * 101, {"title": [too_long(100, 101)]}, id="too_long"),
        pytest.param("Hello!", {"title": [TITLE_CHARACTERS]}, id="characters"),
    ],
)
def test_necessary_form_title(main_user, title, errors):
    data = {
        "title": title,
        "expense_type": ExpenseTypeFactory().pk,
        "year": 1999,
        "january": 100.50,
    }

    form = NecessaryPlanForm(data=data, user=main_user, today=TODAY)

    assert form.errors == errors


def test_copy_form_starts_filled_in(main_user):
    main_user.year = 1987

    form = CopyPlanForm(user=main_user, today=TODAY)

    actual = {
        name: (field.widget.input_type, field.initial)
        for name, field in form.fields.items()
    }

    assert actual == {
        "year_from": ("text", 1999),
        "year_to": ("text", 2000),
        "income": ("checkbox", True),
        "expense": ("checkbox", True),
        "saving": ("checkbox", True),
        "day": ("checkbox", True),
        "necessary": ("checkbox", True),
    }


def test_copy_checkboxes_keep_their_order_and_labels(main_user):
    form = CopyPlanForm(user=main_user, today=TODAY)

    actual = [(name, str(field.label)) for name, field in form.fields.items()]

    assert actual[2:] == [
        ("income", "Pajamų planai"),
        ("expense", "Išlaidų planai"),
        ("saving", "Taupymo planai"),
        ("day", "Dienos planai"),
        ("necessary", "Papildomų būtinų išlaidų planus"),
    ]


def test_copy_blank_data(main_user):
    form = CopyPlanForm(user=main_user, today=TODAY, data={})

    assert form.errors == {
        "year_from": [REQUIRED],
        "year_to": [REQUIRED],
    }


def test_copy_all_checkboxes_unselected(main_user):
    form = CopyPlanForm(
        user=main_user,
        today=TODAY,
        data={
            "year_from": 1999,
            "year_to": 2000,
        },
    )

    assert form.errors == {"__all__": ["Reikia pažymėti nors vieną planą."]}


@pytest.mark.parametrize("year, message", YEARS_OUT_OF_RANGE)
def test_copy_year_out_of_range_is_refused(main_user, year, message):
    form = CopyPlanForm(
        user=main_user,
        today=TODAY,
        data={"year_from": year, "year_to": year, "income": True},
    )

    assert form.errors == {"year_from": [message], "year_to": [message]}


@pytest.mark.parametrize(
    "seeded_years, year_to, messages",
    [
        pytest.param(
            [1999, 2000], 2000, ["2000 metai jau turi planus."], id="year_to_has_plans"
        ),
        pytest.param(
            [2000],
            2000,
            ["Nėra ką kopijuoti.", "2000 metai jau turi planus."],
            id="only_year_to_has_plans",
        ),
        pytest.param([1999], 1999, ["1999 metai jau turi planus."], id="onto_itself"),
    ],
)
def test_copy_refuses_a_kind_it_cannot_copy(main_user, seeded_years, year_to, messages):
    for year in seeded_years:
        IncomePlanFactory(year=year, journal=main_user.journal)

    form = CopyPlanForm(
        user=main_user,
        today=TODAY,
        data={"year_from": 1999, "year_to": year_to, "income": True},
    )

    assert form.errors == {"income": messages}


COPY_CHECKBOX = {
    IncomePlan: "income",
    ExpensePlan: "expense",
    SavingPlan: "saving",
    DayPlan: "day",
    NecessaryPlan: "necessary",
}


def _stored_plans(user, kind, year, months):
    first, *others = months
    plan = kind.factory(journal=user.journal, year=year, month=first, price=first * 100)
    copied = {f: getattr(plan, f) for f in kind.grouping}
    for month in others:
        kind.factory(
            journal=user.journal, year=year, month=month, price=month * 100, **copied
        )
    return plan


def _copy_form(user, kind, year_from):
    form = CopyPlanForm(
        user=user,
        today=TODAY,
        data={
            "year_from": year_from,
            "year_to": year_from + 1,
            COPY_CHECKBOX[kind.model]: True,
        },
    )
    assert form.is_valid(), form.errors
    return form


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_copy_data(main_user, kind):
    plan = _stored_plans(main_user, kind, 1999, [1, 3])
    kind.factory(
        journal=main_user.journal,
        year=1998,
        month=2,
        price=200,
        **{f: getattr(plan, f) for f in kind.grouping},
    )

    _copy_form(main_user, kind, 1999).save()

    actual = kind.model.objects.order_by("year", "month").values_list(
        "year", "month", "price", "journal", *kind.grouping
    )
    category = (main_user.journal.pk, *_grouping_of(kind, plan).values())
    assert list(actual) == [
        (1998, 2, 200, *category),
        (1999, 1, 100, *category),
        (1999, 3, 300, *category),
        (2000, 1, 100, *category),
        (2000, 3, 300, *category),
    ]


def test_copy_a_failing_kind_leaves_no_kind_copied(main_user):
    IncomePlanFactory(journal=main_user.journal, year=1999, month=1)
    ExpensePlanFactory(journal=main_user.journal, year=1999, month=1)
    form = CopyPlanForm(
        user=main_user,
        today=TODAY,
        data={"year_from": 1999, "year_to": 2000, "income": True, "expense": True},
    )
    assert form.is_valid(), form.errors

    def fail_on_expenses(execute, sql, params, many, context):
        if sql.startswith("INSERT") and ExpensePlan._meta.db_table in sql:
            raise IntegrityError("the expense plans failed")
        return execute(sql, params, many, context)

    with (
        pytest.raises(IntegrityError, match="^the expense plans failed$"),
        connection.execute_wrapper(fail_on_expenses),
    ):
        form.save()

    assert not IncomePlan.objects.filter(year=2000).exists()


def _owned_types(kind, journal, title="Mine"):
    return {
        field: type_factory(title=title, journal=journal)
        for field, type_factory in kind.type_factories.items()
    }


def _two_categories(kind, journal, differs_in):
    mine = {**kind.extra, **_owned_types(kind, journal)}
    others = {"title": "Insurance", **_owned_types(kind, journal, title="Other")}
    return mine, {**mine, differs_in: others[differs_in]}


def _plan_data(kind, main_user, second_user):
    types = {f: t.pk for f, t in _owned_types(kind, main_user.journal).items()}
    return {
        "journal": second_user.journal.pk,
        "year": 1999,
        "january": 1.5,
        **kind.extra,
        **types,
    }


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_form_fields(main_user, kind):
    form = kind.form(user=main_user, today=TODAY)

    assert set(form.fields) == {"year", *kind.grouping, *MONTHS}


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_year_starts_at_the_users_year(main_user, kind):
    main_user.year = 1987

    form = kind.form(user=main_user, today=date(1974, 1, 1))

    assert form.fields["year"].initial == 1987


@pytest.mark.parametrize("editing", [False, True], ids=["create", "edit"])
@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_ignores_a_posted_journal(main_user, second_user, kind, editing):
    data = _plan_data(kind, main_user, second_user)
    obj = (
        kind.factory(
            journal=main_user.journal,
            **kind.extra,
            **_owned_types(kind, main_user.journal),
        )
        if editing
        else None
    )

    form = kind.form(user=main_user, today=TODAY, instance=obj, data=data)

    assert form.is_valid()

    form.save()

    assert [plan.journal for plan in kind.model.objects.all()] == [main_user.journal]


@pytest.fixture(params=PLAN_KINDS, ids=lambda k: k.model.__name__)
def zero_month_plan(request, main_user):
    kind = request.param
    jan = kind.factory(journal=main_user.journal, month=1, price=15_000)
    copied = {f: getattr(jan, f) for f in kind.grouping}
    kind.factory(journal=main_user.journal, month=2, price=0, **copied)
    return kind, jan


def test_edit_shows_a_stored_zero_month_as_empty_field(main_user, zero_month_plan):
    kind, jan = zero_month_plan

    form = kind.form(instance=jan, user=main_user, today=TODAY)

    assert "value=" not in str(form["february"])
    assert 'value="150.0"' in str(form["january"])


def test_resave_with_the_zero_month_still_empty_deletes_its_row(
    main_user, zero_month_plan
):
    kind, jan = zero_month_plan
    grouping = {f: jan.serializable_value(f) for f in kind.grouping}
    data = {"year": 1999, **grouping, "january": 150.00, "february": ""}

    form = kind.form(data=data, instance=jan, user=main_user, today=TODAY)
    assert form.is_valid(), form.errors
    form.save()

    assert list(kind.model.objects.values_list("month", "price")) == [(1, 15_000)]


def _months(year, months):
    return {"year": year, **{m: 2.5 for m in MONTHS[:months]}}


def _free_grouping(main_user, kind, year):
    owner = kind.factory(journal=main_user.journal, year=year - 1000)
    grouping = _grouping_of(kind, owner)
    owner.delete()
    return grouping


def _grouping_of(kind, instance):
    return {f: instance.serializable_value(f) for f in kind.grouping}


def _save_query_count(main_user, kind, data, **form_kwargs):
    form = kind.form(user=main_user, today=TODAY, data=data, **form_kwargs)
    assert form.is_valid(), form.errors

    return count_queries(form.save)


def _create_query_count(main_user, kind, year, months):
    data = {**_months(year, months), **_free_grouping(main_user, kind, year)}
    return _save_query_count(main_user, kind, data)


def _edit_query_count(main_user, kind, year, stored, posted):
    instance = _stored_plans(main_user, kind, year, range(1, stored + 1))
    data = {**_months(year, posted), **_grouping_of(kind, instance)}
    return _save_query_count(main_user, kind, data, instance=instance)


def _update_query_count(main_user, kind, year, months):
    return _edit_query_count(main_user, kind, year, stored=months, posted=months)


def _empty_query_count(main_user, kind, year, months):
    return _edit_query_count(main_user, kind, year, stored=months, posted=0)


def _copy_query_count(main_user, kind, year, months):
    _stored_plans(main_user, kind, year, range(1, months + 1))
    return count_queries(_copy_form(main_user, kind, year).save)


@pytest.mark.parametrize(
    "query_count",
    [
        pytest.param(_create_query_count, id="create"),
        pytest.param(_update_query_count, id="update"),
        pytest.param(_empty_query_count, id="empty"),
        pytest.param(_copy_query_count, id="copy"),
    ],
)
def test_save_query_count_does_not_grow_with_months(main_user, query_count):
    # the kind of the most category fields; the five share one save and one copy
    necessary = next(kind for kind in PLAN_KINDS if kind.model is NecessaryPlan)

    few = query_count(main_user, necessary, 2001, 2)
    many = query_count(main_user, necessary, 2004, 12)

    assert many == few
