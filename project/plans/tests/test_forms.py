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
    field_value,
    too_long,
)
from ...expenses.tests.factories import ExpenseTypeFactory
from ...incomes.tests.factories import IncomeTypeFactory
from ...journals.tests.factories import JournalFactory
from ...savings.forms import SavingTypeForm
from ...savings.tests.factories import SavingTypeFactory
from ..forms import (
    CopyPlanForm,
    DayPlanForm,
    IncomePlanForm,
    NecessaryPlanForm,
    SavingPlanForm,
)
from ..models import DayPlan, ExpensePlan, IncomePlan, NecessaryPlan, SavingPlan
from .factories import (
    MONTHS,
    PLAN_KINDS,
    ExpensePlanFactory,
    IncomePlanFactory,
    NecessaryPlanFactory,
    SavingPlanFactory,
)

pytestmark = pytest.mark.django_db

TODAY = date(1999, 1, 1)

NO_MONTH = "Reikia įvesti bent vieno mėnesio sumą."

# what the browser posts for months left empty
BLANK_MONTHS = dict.fromkeys(MONTHS, "")

KINDS = {kind.model: kind for kind in PLAN_KINDS}
DAY, INCOME, NECESSARY = KINDS[DayPlan], KINDS[IncomePlan], KINDS[NecessaryPlan]
# a kind with no category field, with one and with two
KINDS_BY_CATEGORY_COUNT = [DAY, INCOME, NECESSARY]
# its form raises nothing if it reads the Necessary plans, which have its columns too
EXPENSE = KINDS[ExpensePlan]


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_blank_data(main_user, kind):
    form = kind.form(user=main_user, today=TODAY, data={})

    assert form.errors == {field: [REQUIRED] for field in ("year", *kind.grouping)}


def test_plan_month_under_a_cent_is_refused(main_user):
    months = {**{m: -1.00 for m in MONTHS}, "january": 0}
    data = {"year": 1999, "income_type": IncomeTypeFactory().pk, **months}

    form = IncomePlanForm(user=main_user, today=TODAY, data=data)

    assert form.errors == {month: [at_least("0.01")] for month in MONTHS}


def test_a_new_day_plan_without_a_month_is_refused(main_user):
    form = DayPlanForm(user=main_user, today=TODAY, data={"year": 1999, **BLANK_MONTHS})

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


@pytest.mark.parametrize(
    "year, message",
    [
        pytest.param(1973, at_least(1974), id="1973"),
        pytest.param(2051, at_most(2050), id="2051"),
    ],
)
def test_plan_year_out_of_range_is_refused(main_user, year, message):
    data = {"year": year, "income_type": IncomeTypeFactory().pk, "january": 1.5}

    form = IncomePlanForm(user=main_user, today=TODAY, data=data)

    assert form.errors == {"year": [message]}


@pytest.mark.parametrize(
    "kind, titled, message",
    [
        pytest.param(DAY, {}, "1999 metai jau turi planą.", id="DayPlan"),
        pytest.param(
            INCOME, {}, "1999 metai su 'Mine' jau turi planą.", id="IncomePlan"
        ),
        pytest.param(
            EXPENSE, {}, "1999 metai su 'Mine' jau turi planą.", id="ExpensePlan"
        ),
        # its form adds a check of its own to the one the kinds share
        pytest.param(
            KINDS[SavingPlan],
            {},
            "1999 metai su 'Mine' jau turi planą.",
            id="SavingPlan",
        ),
        pytest.param(
            NECESSARY,
            {"title": "Rent"},
            "1999 metai su 'Mine ir Rent' jau turi planą.",
            id="NecessaryPlan",
        ),
    ],
)
def test_plan_duplicate_is_refused(main_user, kind, titled, message):
    category = {**_new_category(kind, main_user.journal, title="Mine"), **titled}
    # not the month posted: a plan is its year and category
    plan = kind.factory(year=1999, month=12, journal=main_user.journal, **category)

    form = kind.form(
        user=main_user,
        today=TODAY,
        data={"year": 1999, **_posted_category_of(kind, plan), "january": 666.00},
    )

    assert form.errors == {
        "__all__": [message],
        **{field: [""] for field in ("year", *kind.grouping)},
    }


@pytest.mark.parametrize(
    "kind, differs_in",
    [
        pytest.param(DAY, "journal", id="DayPlan-journal"),
        pytest.param(INCOME, "income_type", id="IncomePlan-income_type"),
        pytest.param(INCOME, "year", id="IncomePlan-year"),
        pytest.param(NECESSARY, "expense_type", id="NecessaryPlan-expense_type"),
        pytest.param(NECESSARY, "title", id="NecessaryPlan-title"),
    ],
)
def test_a_plan_beside_another_is_not_a_duplicate(main_user, kind, differs_in):
    category = _new_category(kind, main_user.journal)
    mine = {"year": 1999, "journal": main_user.journal, **category}
    kind.factory(month=1, **_differing(kind, main_user.journal, mine, differs_in))

    form = kind.form(
        user=main_user,
        today=TODAY,
        data={"year": 1999, **_posted_category(kind, category), "january": 15.00},
    )

    assert form.is_valid(), form.errors


@pytest.mark.parametrize(
    "january, price",
    [
        pytest.param(0.01, 1, id="a_cent"),
        pytest.param("12,1", 1210, id="decimal_comma"),
    ],
)
def test_a_new_plan_stores_each_month_in_cents(main_user, january, price):
    income_type = IncomeTypeFactory()

    form = IncomePlanForm(
        data={
            "year": 1999,
            "income_type": income_type.pk,
            "january": january,
            "march": 2.5,
        },
        user=main_user,
        today=TODAY,
    )
    assert form.is_valid(), form.errors
    form.save()

    actual = IncomePlan.objects.order_by("month").values_list(
        "month", "price", "year", "income_type"
    )
    assert list(actual) == [
        (1, price, 1999, income_type.pk),
        (3, 250, 1999, income_type.pk),
    ]


@pytest.mark.parametrize(
    "kind", [*KINDS_BY_CATEGORY_COUNT, EXPENSE], ids=lambda k: k.model.__name__
)
def test_plan_edit_opens_on_its_own_months(main_user, kind):
    category = _new_category(kind, main_user.journal)
    plans = {"journal": main_user.journal, **category}
    plan_jan = kind.factory(year=1999, month=1, price=15_000, **plans)
    kind.factory(year=1999, month=12, price=30_000, **plans)
    kind.factory(year=1998, month=2, **plans)
    for field in kind.grouping:
        other = _differing(kind, main_user.journal, category, field)
        kind.factory(year=1999, month=3, journal=main_user.journal, **other)

    form = kind.form(instance=plan_jan, user=main_user, today=TODAY)

    assert form.initial == {
        "year": 1999,
        **_posted_category_of(kind, plan_jan),
        "january": 150.00,
        "december": 300.00,
    }


def test_plan_edit_locks_all_but_its_months(main_user):
    instance = NecessaryPlanFactory(journal=main_user.journal)

    form = NecessaryPlanForm(instance=instance, user=main_user, today=TODAY)

    actual = {
        name: (field.disabled, field.widget.attrs.get("readonly", False))
        for name, field in form.fields.items()
    }
    assert actual == {
        **dict.fromkeys(("year", "expense_type", "title"), (True, True)),
        **dict.fromkeys(MONTHS, (False, False)),
    }


@pytest.mark.parametrize(
    "kind", KINDS_BY_CATEGORY_COUNT, ids=lambda k: k.model.__name__
)
def test_plan_edit_rewrites_only_its_own_rows(main_user, second_user, kind):
    category = _new_category(kind, main_user.journal)
    plans = {"journal": main_user.journal, **category}
    plan_jan = kind.factory(year=2026, month=1, price=10000, **plans)
    kind.factory(year=2026, month=2, price=20000, **plans)
    kind.factory(year=2026, month=3, price=25000, **plans)
    for year, month in ((2025, 2), (2025, 4), (2027, 2), (2027, 4)):
        kind.factory(year=year, month=month, price=500, **plans)
    # my category on their rows: only the journal tells them apart
    theirs = {"journal": second_user.journal, **category}
    # the other categories each differ from mine in one field
    others = [
        _differing(kind, main_user.journal, category, field) for field in kind.grouping
    ]
    for month in (2, 3, 4):
        kind.factory(year=2026, month=month, price=700, **theirs)
        for other in others:
            row = {"journal": main_user.journal, **other}
            kind.factory(year=2026, month=month, price=900, **row)
    posted = _posted_category_of(kind, plan_jan)

    form = kind.form(
        data={
            "year": 2026,
            **posted,
            "january": 150.00,
            "february": "",
            "march": 300.00,
            "april": 400.00,
        },
        instance=plan_jan,
        user=main_user,
        today=TODAY,
    )
    assert form.is_valid(), form.errors
    form.save()

    mine = (main_user.journal.pk, *posted.values())
    their = (second_user.journal.pk, *posted.values())
    actual = kind.model.objects.values_list(
        "year", "month", "price", "journal", *kind.grouping
    )
    assert sorted(actual) == sorted(
        [
            (2025, 2, 500, *mine),
            (2025, 4, 500, *mine),
            (2026, 1, 15000, *mine),
            (2026, 3, 30000, *mine),
            (2026, 4, 40000, *mine),
            (2027, 2, 500, *mine),
            (2027, 4, 500, *mine),
            *((2026, month, 700, *their) for month in (2, 3, 4)),
            *(
                (
                    2026,
                    month,
                    900,
                    main_user.journal.pk,
                    *_posted_category(kind, other).values(),
                )
                for month in (2, 3, 4)
                for other in others
            ),
        ]
    )


def _save_edit(user, plan_form, plan, data):
    form = plan_form(data=data, instance=plan, user=user, today=TODAY)
    assert form.is_valid(), form.errors
    form.save()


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
    _save_edit(main_user, NecessaryPlanForm, january, data)

    actual = NecessaryPlan.objects.order_by("price").values_list(
        "year", "expense_type__title", "title", "month", "price"
    )
    assert list(actual) == [
        (1998, "Rent", "Mine", 1, 300),
        (2000, "Rent", "Mine", 1, 400),
        (1999, "Rent", "Other", 1, 500),
        (1999, "Food", "Mine", 1, 600),
    ]


@pytest.mark.parametrize(
    "stored",
    [
        pytest.param({"year": 1999, "title": "TV"}, id="short_title"),
        pytest.param({"year": 1999, "title": "Rent (flat)"}, id="title_characters"),
        pytest.param({"year": 1999, "title": " TV "}, id="title_edge_spaces"),
        pytest.param({"year": 1973, "title": "Rent"}, id="year"),
    ],
)
def test_an_edit_keeps_a_locked_value_older_than_its_rule(main_user, stored):
    rent, food = ExpenseTypeFactory(title="Rent"), ExpenseTypeFactory(title="Food")
    january = NecessaryPlanFactory(**stored, expense_type=rent, month=1, price=100)

    data = {"year": 2000, "title": "Posted", "expense_type": food.pk}
    months = {"january": 2.5, "march": 3}
    _save_edit(main_user, NecessaryPlanForm, january, {**data, **months})

    actual = NecessaryPlan.objects.order_by("month").values_list(
        "year", "title", "expense_type__title", "month", "price"
    )
    plan = (stored["year"], stored["title"], "Rent")
    assert list(actual) == [(*plan, 1, 250), (*plan, 3, 300)]


def test_a_saving_plan_edit_offers_its_own_closed_fund_alone(main_user):
    main_user.year = 1999
    own = SavingTypeFactory(title="Own", closed=1998)
    SavingTypeFactory(title="Another")
    plan = SavingPlanFactory(journal=main_user.journal, year=1999, saving_type=own)

    form = SavingPlanForm(instance=plan, user=main_user, today=TODAY)

    assert list(form.fields["saving_type"].queryset) == [own]


def test_a_saving_plan_edit_saves_on_its_own_closed_fund(main_user):
    main_user.year = 1999
    own = SavingTypeFactory(title="Own", closed=1998)
    another = SavingTypeFactory(title="Another")
    plans = {"journal": main_user.journal, "year": 1999, "saving_type": own}
    january = SavingPlanFactory(month=1, price=10_000, **plans)
    SavingPlanFactory(month=2, price=20_000, **plans)

    data = {"year": 1999, "saving_type": another.pk}
    months = {"january": 150.00, "february": "", "march": 300.00}
    _save_edit(main_user, SavingPlanForm, january, {**data, **months})

    actual = SavingPlan.objects.order_by("month").values_list(
        "saving_type__title", "year", "month", "price", "journal"
    )
    assert list(actual) == [
        ("Own", 1999, 1, 15_000, main_user.journal.pk),
        ("Own", 1999, 3, 30_000, main_user.journal.pk),
    ]


def test_a_new_saving_plan_offers_the_funds_open_in_the_selected_year(main_user):
    main_user.year = 1999
    SavingTypeFactory(title="Closed", closed=1998)
    still_open = SavingTypeFactory(title="Open")

    form = SavingPlanForm(user=main_user, today=TODAY)

    assert list(form.fields["saving_type"].queryset) == [still_open]


def test_a_new_saving_plan_refuses_a_fund_closed_in_the_selected_year(main_user):
    main_user.year = 1999
    closed = SavingTypeFactory(title="Closed", closed=1998)

    # a year the Fund was open in, so its list alone refuses it
    form = SavingPlanForm(
        data={"year": 1998, "saving_type": closed.pk, "january": 1.5},
        user=main_user,
        today=TODAY,
    )

    assert form.errors == {"saving_type": [INVALID_CHOICE]}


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
def test_a_saving_plan_is_told_of_its_months_alone(main_user, january, field, message):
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


def test_copy_form_names_its_years_and_plans(main_user):
    form = CopyPlanForm(user=main_user, today=TODAY)

    assert {name: str(field.label) for name, field in form.fields.items()} == {
        "year_from": "Kopijuoti iš",
        "year_to": "Kopijuoti į",
        "income": "Pajamų planai",
        "expense": "Išlaidų planai",
        "saving": "Taupymo planai",
        "day": "Dienos planai",
        "necessary": "Papildomų būtinų išlaidų planus",
    }


@pytest.mark.parametrize(
    "data, errors",
    [
        pytest.param({}, {"year_from": [REQUIRED], "year_to": [REQUIRED]}, id="blank"),
        pytest.param(
            {"year_from": 1999, "year_to": 2000},
            {"__all__": ["Reikia pažymėti nors vieną planą."]},
            id="no_kind_ticked",
        ),
        pytest.param(
            {"year_from": 1973, "year_to": 1973, "income": True},
            {"year_from": [at_least(1974)], "year_to": [at_least(1974)]},
            id="1973",
        ),
        pytest.param(
            {"year_from": 2051, "year_to": 2051, "income": True},
            {"year_from": [at_most(2050)], "year_to": [at_most(2050)]},
            id="2051",
        ),
    ],
)
def test_copy_refuses_a_form_filled_in_wrong(main_user, data, errors):
    form = CopyPlanForm(user=main_user, today=TODAY, data=data)

    assert form.errors == errors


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


def test_copy_refuses_a_year_holding_a_closed_funds_plan_alone(main_user):
    SavingPlanFactory(year=1999, saving_type=SavingTypeFactory(title="Open"))
    closed = SavingTypeFactory(title="Closed", closed=1999)
    SavingPlanFactory(year=2000, saving_type=closed)

    data = {"year_from": 1999, "year_to": 2000, "saving": True}
    form = CopyPlanForm(user=main_user, today=TODAY, data=data)

    assert form.errors == {"saving": ["2000 metai jau turi planus."]}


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
    plans = {"journal": user.journal, "year": year, **_category_of(kind, plan)}
    for month in others:
        kind.factory(month=month, price=month * 100, **plans)
    return plan


def _copy_form(user, kind, year_from, year_to):
    form = CopyPlanForm(
        user=user,
        today=TODAY,
        data={
            "year_from": year_from,
            "year_to": year_to,
            COPY_CHECKBOX[kind.model]: True,
        },
    )
    assert form.is_valid(), form.errors
    return form


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_copy_data(main_user, second_user, kind):
    plan = _stored_plans(main_user, kind, 1999, [1, 3])
    owned = _category_of(kind, plan)
    kind.factory(journal=main_user.journal, year=1998, month=2, price=200, **owned)
    theirs = {"journal": second_user.journal, **owned}
    kind.factory(year=1999, month=5, price=500, **theirs)
    kind.factory(year=2000, month=6, price=600, **theirs)

    _copy_form(main_user, kind, 1999, 2000).save()

    actual = kind.model.objects.order_by("year", "month").values_list(
        "year", "month", "price", "journal", *kind.grouping
    )
    posted = _posted_category_of(kind, plan).values()
    category = (main_user.journal.pk, *posted)
    their_category = (second_user.journal.pk, *posted)
    assert list(actual) == [
        (1998, 2, 200, *category),
        (1999, 1, 100, *category),
        (1999, 3, 300, *category),
        (1999, 5, 500, *their_category),
        (2000, 1, 100, *category),
        (2000, 3, 300, *category),
        (2000, 6, 600, *their_category),
    ]


@pytest.mark.parametrize(
    "year_from",
    [
        pytest.param(1999, id="to_a_later_year"),
        pytest.param(2002, id="to_an_earlier_year"),
    ],
)
def test_copy_leaves_out_the_funds_closed_before_its_year(main_user, year_from):
    closes = {"Before": 1999, "Same": 2000, "After": 2001, "Open": None}
    for price, (title, closed) in enumerate(closes.items(), start=1):
        fund = SavingTypeFactory(title=title, closed=closed)
        plans = {"year": year_from, "saving_type": fund}
        SavingPlanFactory(**plans, month=1, price=price)
        SavingPlanFactory(**plans, month=12, price=0)

    _copy_form(main_user, KINDS[SavingPlan], year_from, 2000).save()

    actual = SavingPlan.objects.filter(year=2000).values_list(
        "saving_type__title", "month", "price"
    )
    assert sorted(actual) == [
        ("After", 1, 3),
        ("After", 12, 0),
        ("Open", 1, 4),
        ("Open", 12, 0),
        ("Same", 1, 2),
        ("Same", 12, 0),
    ]


def test_a_closed_fund_keeps_its_close_year_after_a_copy(main_user):
    closed = SavingTypeFactory(title="Closed", closed=1999)
    SavingPlanFactory(year=1999, saving_type=closed)
    SavingPlanFactory(year=1999, saving_type=SavingTypeFactory(title="Open"))

    _copy_form(main_user, KINDS[SavingPlan], 1999, 2000).save()

    form = SavingTypeForm(
        data={
            "journal": main_user.journal.pk,
            "title": "Renamed",
            "type": "funds",
            "fee_source": "investment",
            "closed": 1999,
        },
        instance=closed,
        user=main_user,
        today=TODAY,
    )
    assert form.is_valid(), form.errors
    form.save()

    closed.refresh_from_db()
    assert (closed.title, closed.closed) == ("Renamed", 1999)


def _copy_funds_query_count(user, year, funds):
    for i in range(funds):
        fund = SavingTypeFactory(title=f"Fund {year} {i}", closed=year + 1)
        SavingPlanFactory(year=year, saving_type=fund)

    kind = KINDS[SavingPlan]
    return count_queries(lambda: _copy_form(user, kind, year, year + 1).save())


def test_copy_query_count_does_not_grow_with_the_funds(main_user):
    few = _copy_funds_query_count(main_user, 2001, 2)
    many = _copy_funds_query_count(main_user, 2004, 6)

    assert many == few


@pytest.mark.parametrize("ticked", PLAN_KINDS[:2], ids=lambda k: k.model.__name__)
def test_copy_leaves_the_unticked_kinds_as_they_are(main_user, ticked):
    for kind in PLAN_KINDS:
        kind.factory(journal=main_user.journal, year=1999)

    _copy_form(main_user, ticked, 1999, 2000).save()

    actual = {
        kind.model: sorted(kind.model.objects.values_list("year", flat=True))
        for kind in PLAN_KINDS
    }
    as_seeded = {kind.model: [1999] for kind in PLAN_KINDS}
    assert actual == {**as_seeded, ticked.model: [1999, 2000]}


def test_copy_a_failing_kind_leaves_no_kind_copied(main_user):
    IncomePlanFactory(journal=main_user.journal, year=1999, month=1)
    ExpensePlanFactory(journal=main_user.journal, year=1999, month=1)
    form = CopyPlanForm(
        user=main_user,
        today=TODAY,
        data={"year_from": 1999, "year_to": 2000, "income": True, "expense": True},
    )
    assert form.is_valid(), form.errors

    # the second kind written fails, whichever it is
    inserts = []

    def fail_on_the_second_insert(execute, sql, params, many, context):
        if sql.startswith("INSERT"):
            inserts.append(sql)
            if len(inserts) == 2:
                raise IntegrityError("the second kind failed")
        return execute(sql, params, many, context)

    with (
        pytest.raises(IntegrityError, match="^the second kind failed$"),
        connection.execute_wrapper(fail_on_the_second_insert),
    ):
        form.save()

    stored = [
        list(model.objects.values_list("year", flat=True))
        for model in (IncomePlan, ExpensePlan)
    ]
    assert stored == [[1999], [1999]]


def _new_category(kind, journal, title="Mine"):
    types = {
        field: type_factory(title=title, journal=journal)
        for field, type_factory in kind.type_factories.items()
    }
    return {**types, **kind.extra}


def _differing(kind, journal, plan, differs_in):
    """The plan's fields, one of them another's."""
    others = {
        **_new_category(kind, journal, title="Other"),
        "title": "Insurance",
        "year": 1998,
        "journal": JournalFactory(title="Other"),
    }
    return {**plan, differs_in: others[differs_in]}


def _category_of(kind, plan):
    return {field: getattr(plan, field) for field in kind.grouping}


def _posted_category(kind, category):
    return _posted_category_of(kind, kind.model(**category))


def _posted_new_category(kind, journal):
    return _posted_category(kind, _new_category(kind, journal))


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
def test_plan_form_fields(main_user, kind):
    form = kind.form(user=main_user, today=TODAY)

    assert list(form.fields) == ["year", *kind.grouping, *MONTHS]


@pytest.mark.parametrize(
    "plan_form, field, label",
    [
        pytest.param(IncomePlanForm, "income_type", "Pajamų rūšis", id="income"),
        pytest.param(SavingPlanForm, "saving_type", "Taupymas", id="saving"),
        pytest.param(NecessaryPlanForm, "expense_type", "Išlaidų rūšis", id="expense"),
        pytest.param(NecessaryPlanForm, "title", "Pavadinimas", id="title"),
    ],
)
def test_plan_form_labels_its_category(main_user, plan_form, field, label):
    form = plan_form(user=main_user, today=TODAY)

    assert form.fields[field].label == label


def test_plan_form_labels_its_year_and_months(main_user):
    form = DayPlanForm(user=main_user, today=TODAY)

    assert {name: str(field.label) for name, field in form.fields.items()} == {
        "year": "Metai",
        "january": "Sausis",
        "february": "Vasaris",
        "march": "Kovas",
        "april": "Balandis",
        "may": "Gegužė",
        "june": "Birželis",
        "july": "Liepa",
        "august": "Rugpjūtis",
        "september": "Rugsėjis",
        "october": "Spalis",
        "november": "Lapkritis",
        "december": "Gruodis",
    }


@pytest.mark.parametrize("editing", [False, True], ids=["create", "edit"])
def test_plan_ignores_a_posted_journal(main_user, second_user, editing):
    income_type = IncomeTypeFactory()
    data = {
        "journal": second_user.journal.pk,
        "year": 1999,
        "income_type": income_type.pk,
        "january": 1.5,
    }
    obj = None
    if editing:
        obj = IncomePlanFactory(year=1999, month=1, income_type=income_type)

    form = IncomePlanForm(user=main_user, today=TODAY, instance=obj, data=data)
    assert form.is_valid(), form.errors
    form.save()

    assert [plan.journal for plan in IncomePlan.objects.all()] == [main_user.journal]


@pytest.fixture
def january_beside_a_zero_month(main_user):
    january = IncomePlanFactory(year=1999, month=1, price=15_000)
    IncomePlanFactory(year=1999, month=2, price=0, income_type=january.income_type)
    return january


def test_edit_shows_a_stored_zero_month_as_empty_field(
    main_user, january_beside_a_zero_month
):
    form = IncomePlanForm(
        instance=january_beside_a_zero_month, user=main_user, today=TODAY
    )

    drawn = {month: field_value(str(form), month) for month in ("january", "february")}
    assert drawn == {"january": "150.00", "february": ""}


@pytest.mark.parametrize(
    "february, stored",
    [
        pytest.param("", [(1, 15_000)], id="still_empty"),
        pytest.param(2.5, [(1, 15_000), (2, 250)], id="filled_in"),
    ],
)
def test_resave_replaces_a_stored_zero_month(
    main_user, january_beside_a_zero_month, february, stored
):
    january = january_beside_a_zero_month
    data = {
        "year": 1999,
        "income_type": january.income_type.pk,
        "january": 150.00,
        "february": february,
    }

    _save_edit(main_user, IncomePlanForm, january, data)

    actual = IncomePlan.objects.order_by("month").values_list("month", "price")
    assert list(actual) == stored


def _months(year, months):
    return {"year": year, **{m: 2.5 for m in MONTHS[:months]}}


def _posted_category_of(kind, instance):
    return {f: instance.serializable_value(f) for f in kind.grouping}


def _save_query_count(main_user, kind, data, **form_kwargs):
    form = kind.form(user=main_user, today=TODAY, data=data, **form_kwargs)
    assert form.is_valid(), form.errors

    return count_queries(form.save)


def _create_query_count(main_user, kind, year, months):
    data = {**_months(year, months), **_posted_new_category(kind, main_user.journal)}
    return _save_query_count(main_user, kind, data)


def _edit_query_count(main_user, kind, year, stored, posted):
    instance = _stored_plans(main_user, kind, year, range(1, stored + 1))
    data = {**_months(year, posted), **_posted_category_of(kind, instance)}
    return _save_query_count(main_user, kind, data, instance=instance)


def _update_query_count(main_user, kind, year, months):
    return _edit_query_count(main_user, kind, year, stored=months, posted=months)


def _empty_query_count(main_user, kind, year, months):
    return _edit_query_count(main_user, kind, year, stored=months, posted=0)


def _copy_query_count(main_user, kind, year, months):
    _stored_plans(main_user, kind, year, range(1, months + 1))
    return count_queries(_copy_form(main_user, kind, year, year + 1).save)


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
    few = query_count(main_user, NECESSARY, 2001, 2)
    many = query_count(main_user, NECESSARY, 2004, 12)

    assert many == few
