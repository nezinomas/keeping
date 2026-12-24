import re
from datetime import UTC, date, datetime

import pytest

from ...accounts.tests.factories import AccountFactory
from ...bookkeeping.tests.factories import SavingWorthFactory
from ...bookkeeping.tests.helper import quiet_syncs
from ...core.tests.utils import (
    ACCOUNT_CLOSED,
    EXPANDS,
    FUND_CLOSED,
    INVALID_CHOICE,
    NO_AMOUNT,
    NO_LATIN_LETTER_OR_DIGIT,
    OPTIONS,
    PICK,
    REQUIRED,
    at_least,
    count_queries,
    not_a_choice,
    slug_taken,
    too_long,
    too_short,
)
from ...journals.tests.factories import JournalFactory
from ...plans.tests.factories import SavingPlanFactory
from ...transactions.tests.factories import SavingChangeFactory, SavingCloseFactory
from ..forms import SavingForm, SavingTypeForm
from ..models import Saving, SavingType
from .factories import SavingFactory, SavingTypeFactory

pytestmark = pytest.mark.django_db

TODAY = date(1999, 1, 1)


def test_saving_type_init(main_user):
    form = SavingTypeForm(user=main_user, today=TODAY)

    assert form.fields["journal"].initial == main_user.journal
    assert form.fields["journal"].disabled


def test_saving_type_init_fields(main_user):
    form = SavingTypeForm(user=main_user, today=TODAY).as_p()

    assert re.findall(r'<(input type="\w+"|select|textarea) name="(\w+)"', form) == [
        ('input type="text"', "title"),
        ("select", "type"),
        ("select", "fee_source"),
        ('input type="text"', "closed"),
        ('input type="hidden"', "journal"),
    ]


@pytest.mark.parametrize(
    ("field", "label"),
    [
        ("title", "Fondas"),
        ("closed", "Uždaryta"),
        ("type", "Tipas"),
        ("fee_source", "Mokestis nuskaitomas"),
    ],
)
def test_saving_type_form_labels(main_user, field, label):
    form = SavingTypeForm(user=main_user, today=TODAY)

    assert form[field].label == label


@pytest.mark.parametrize(
    "closed",
    [
        ("2000"),
        (2000),
    ],
)
def test_saving_type_valid_data(main_user, closed):
    form = SavingTypeForm(
        user=main_user,
        today=TODAY,
        data={
            "title": "Title",
            "closed": closed,
            "type": "funds",
            "fee_source": "investment",
        },
    )

    assert form.is_valid()

    data = form.save()

    assert data.title == "Title"
    assert data.closed == 2000
    assert data.journal == main_user.journal


@pytest.mark.parametrize("closed", [1999, None])
def test_saving_type_with_no_close_year_saves_open(main_user, closed):
    fund = SavingTypeFactory(closed=closed)
    form = SavingTypeForm(
        user=main_user,
        today=TODAY,
        instance=fund,
        data={
            "title": "Title",
            "closed": "",
            "type": "funds",
            "fee_source": "investment",
        },
    )

    assert form.is_valid()
    assert form.save().closed is None


FUND_ROWS = {
    "buy": lambda fund, year: SavingFactory(saving_type=fund, date=date(year, 6, 1)),
    "sell": lambda fund, year: SavingCloseFactory(
        from_account=fund, date=date(year, 6, 1)
    ),
    "switch_out": lambda fund, year: SavingChangeFactory(
        from_account=fund, date=date(year, 6, 1)
    ),
    "switch_in": lambda fund, year: SavingChangeFactory(
        to_account=fund, date=date(year, 6, 1)
    ),
    "worth": lambda fund, year: SavingWorthFactory(
        saving_type=fund,
        date=datetime(year, 6, 1, tzinfo=UTC),
    ),
    "plan": lambda fund, year: SavingPlanFactory(saving_type=fund, year=year),
}


def _fund_form(user, fund, closed):
    return SavingTypeForm(
        user=user,
        today=TODAY,
        instance=fund,
        data={
            "title": fund.title,
            "closed": closed,
            "type": "funds",
            "fee_source": "investment",
        },
    )


CLOSE_REFUSED = {
    "closed": ["Negalima uždaryti anksčiau nei 2001: tais metais yra įrašų."]
}


@pytest.mark.parametrize(
    "row, closed, errors",
    [
        *[
            pytest.param(row, "2000", CLOSE_REFUSED, id=f"2000-{row}")
            for row in FUND_ROWS
        ],
        pytest.param("buy", "2001", {}, id="2001-buy"),
        pytest.param("buy", "2005", {}, id="2005-buy"),
        pytest.param("buy", "", {}, id="blank-buy"),
    ],
)
def test_saving_type_close_year_not_before_its_rows(main_user, row, closed, errors):
    with quiet_syncs():
        fund = SavingTypeFactory()
        FUND_ROWS[row](fund, 1999)
        FUND_ROWS[row](fund, 2001)

    assert _fund_form(main_user, fund, closed).errors == errors


def test_saving_type_close_year_query_count(main_user):
    def queries(fund, rows):
        with quiet_syncs():
            for year in range(1999, 1999 + rows):
                for make in FUND_ROWS.values():
                    make(fund, year)
        form = _fund_form(main_user, fund, "2010")
        return count_queries(form.is_valid)

    assert queries(SavingTypeFactory(title="F2"), 2) == queries(
        SavingTypeFactory(title="F4"), 4
    )


def test_saving_type_fee_source_field(main_user):
    form = SavingTypeForm(user=main_user, today=TODAY).as_p()

    assert '<select name="fee_source"' in form
    assert '<label for="id_fee_source">Mokestis nuskaitomas:</label>' in form
    assert '<option value="investment" selected>iš investicijos</option>' in form
    assert '<option value="account">iš sąskaitos</option>' in form


@pytest.mark.parametrize("fee_source", ["investment", "account"])
def test_saving_type_saves_fee_source(main_user, fee_source):
    form = SavingTypeForm(
        user=main_user,
        today=TODAY,
        data={"title": "Title", "type": "funds", "fee_source": fee_source},
    )

    assert form.is_valid()
    assert form.save().fee_source == fee_source


def test_saving_type_rejects_unknown_fee_source(main_user):
    form = SavingTypeForm(
        user=main_user,
        today=TODAY,
        data={"title": "Title", "type": "funds", "fee_source": "bank"},
    )

    assert form.errors == {"fee_source": [not_a_choice("bank")]}


def test_saving_type_title_max_symbols(main_user):
    title = "a" * 50
    form = SavingTypeForm(
        user=main_user,
        today=TODAY,
        data={
            "title": title,
            "journal": JournalFactory(),
            "type": "funds",
            "fee_source": "investment",
        },
    )

    assert form.is_valid()

    form.save()

    assert SavingType.objects.first().title == title


@pytest.mark.parametrize(
    "user_year, expect",
    [
        (3000, [PICK, "S1"]),
        (1000, [PICK, "S1", "S2"]),
        (2000, [PICK, "S1", "S2"]),
    ],
    ids=["after_closed", "before_closed", "closed_year"],
)
def test_saving_type_closed(main_user, user_year, expect):
    main_user.year = user_year
    main_user.save()

    SavingTypeFactory(title="S1")
    SavingTypeFactory(title="S2", closed=2000)

    form = SavingForm(user=main_user, today=TODAY, data={})

    options = OPTIONS.findall(str(form["saving_type"]))
    assert [text for _value, _selected, text in options] == expect


@pytest.mark.parametrize(
    "existing, title, message",
    [
        pytest.param([], None, REQUIRED, id="null"),
        pytest.param([], "aa", too_short(3, 2), id="too_short"),
        pytest.param([], "a" * 255, too_long(50, 255), id="too_long"),
        pytest.param(["Finbee"], "Finbee", "„Finbee“ jau yra.", id="title_taken"),
        pytest.param(
            ["Būstas"],
            "Bustas",
            slug_taken("Būstas"),
            id="slug_taken",
        ),
        pytest.param([], "Fondas ½", EXPANDS, id="expanding"),
        pytest.param([], "€€€", NO_LATIN_LETTER_OR_DIGIT, id="empty_slug"),
    ],
)
def test_saving_type_title_refused(main_user, existing, title, message):
    for existing_title in existing:
        SavingType.objects.create(title=existing_title, journal=main_user.journal)

    form = SavingTypeForm(
        user=main_user,
        today=TODAY,
        data={"title": title, "type": "funds", "fee_source": "investment"},
    )

    assert form.errors == {"title": [message]}


def test_saving_type_title_taken_in_other_journal(main_user, second_user):
    SavingType.objects.create(title="Finbee", journal=second_user.journal)

    form = SavingTypeForm(
        user=main_user,
        today=TODAY,
        data={"title": "Finbee", "type": "funds", "fee_source": "investment"},
    )

    assert form.is_valid()


def test_saving_type_edit_keeps_own_title(main_user):
    obj = SavingType.objects.create(title="Finbee", journal=main_user.journal)

    form = SavingTypeForm(
        user=main_user,
        today=TODAY,
        instance=obj,
        data={"title": "Finbee", "type": "funds", "fee_source": "investment"},
    )

    assert form.is_valid()


def test_saving_type_title_without_character_rule(main_user):
    form = SavingTypeForm(
        user=main_user,
        today=TODAY,
        data={
            "title": "Artea Ambicingas Index 16+",
            "type": "funds",
            "fee_source": "investment",
        },
    )

    assert form.is_valid()


def test_saving_year_initial_value(main_user):
    main_user.year = 2003

    form = SavingForm(user=main_user, today=date(1974, 1, 1)).as_p()

    assert '<input type="text" name="date" value="2003-01-01"' in form


def test_saving_form_widgets(main_user):
    form = SavingForm(user=main_user, today=TODAY)

    assert form["date"].widget_type == "datepicker"
    assert form["remark"].field.widget.attrs["rows"] == 3


@pytest.mark.parametrize(
    ("field", "label"),
    [
        ("date", "Data"),
        ("account", "Iš sąskaitos"),
        ("price", "Suma"),
        ("fee", "Mokesčiai"),
        ("remark", "Pastaba"),
        ("saving_type", "Fondas"),
    ],
)
def test_saving_form_labels(main_user, field, label):
    form = SavingForm(user=main_user, today=TODAY)

    assert form[field].label == label


def test_saving_select_first_account(main_user, second_user):
    AccountFactory(title="S1", journal=second_user.journal)
    # the first by title is neither the oldest nor the newest
    s3, s2, s4 = (AccountFactory(title=title) for title in ("S3", "S2", "S4"))

    form = SavingForm(user=main_user, today=TODAY)

    assert OPTIONS.findall(str(form["account"])) == [
        ("", "", PICK),
        (str(s2.pk), " selected", "S2"),
        (str(s3.pk), "", "S3"),
        (str(s4.pk), "", "S4"),
    ]


@pytest.mark.parametrize(
    "amounts, expect_price, expect_fee",
    [
        pytest.param({"price": 0.01, "fee": 0.01}, 1, 1, id="price_and_fee"),
        pytest.param({"price": "", "fee": 0.01}, 0, 1, id="only_fee_empty_price"),
        pytest.param({"price": None, "fee": 0.01}, 0, 1, id="only_fee_none_price"),
        pytest.param({"price": 0, "fee": 0.01}, 0, 1, id="only_fee_zero_price"),
        pytest.param({"price": 0.01}, 1, 0, id="no_fee"),
        pytest.param({"price": 0.01, "fee": ""}, 1, 0, id="empty_fee"),
        pytest.param({"price": 0.01, "fee": None}, 1, 0, id="none_fee"),
        pytest.param({"price": "12,1", "fee": "0,55"}, 1210, 55, id="decimal_comma"),
    ],
)
def test_saving_valid_data(main_user, amounts, expect_price, expect_fee):
    a = AccountFactory()
    t = SavingTypeFactory()

    form = SavingForm(
        user=main_user,
        today=TODAY,
        data={
            "date": "1999-01-01",
            "remark": "remark",
            "account": a.pk,
            "saving_type": t.pk,
        }
        | amounts,
    )

    assert form.is_valid(), form.errors

    actual = Saving.objects.get(pk=form.save().pk)

    assert (
        actual.date,
        actual.price,
        actual.fee,
        actual.remark,
        actual.account,
        actual.saving_type,
    ) == (date(1999, 1, 1), expect_price, expect_fee, "remark", a, t)


@pytest.mark.parametrize("year", [1996, 2001])
def test_saving_invalid_date(main_user, year):
    main_user.journal.first_record = date(1997, 1, 1)
    main_user.journal.save()
    a = AccountFactory()
    t = SavingTypeFactory()

    form = SavingForm(
        user=main_user,
        today=TODAY,
        data={
            "date": f"{year}-01-01",
            "price": "10",
            "fee": "2",
            "remark": "remark",
            "account": a.pk,
            "saving_type": t.pk,
        },
    )

    assert form.errors == {"date": ["Metai turi būti tarp 1997 ir 2000"]}


@pytest.mark.parametrize(
    "fund_closed, account_closed, posted, errors",
    [
        pytest.param(
            1999, None, "2000-01-01", {"date": [FUND_CLOSED]}, id="fund_after_closed"
        ),
        pytest.param(1999, None, "1999-12-31", {}, id="fund_closed_year"),
        pytest.param(1999, None, "1998-12-31", {}, id="fund_before_closed"),
        pytest.param(
            None,
            1999,
            "2000-03-01",
            {"date": [ACCOUNT_CLOSED]},
            id="account_after_closed",
        ),
        pytest.param(None, 1999, "1999-12-31", {}, id="account_closed_year"),
        pytest.param(
            1999,
            1999,
            "2000-03-01",
            {"date": [FUND_CLOSED, ACCOUNT_CLOSED]},
            id="fund_and_account_after_closed",
        ),
    ],
)
def test_saving_date_after_the_parent_closed(
    main_user, fund_closed, account_closed, posted, errors
):
    main_user.year = 1999
    main_user.journal.first_record = date(1998, 1, 1)
    main_user.journal.save()
    a = AccountFactory(closed=account_closed)
    t = SavingTypeFactory(closed=fund_closed)

    form = SavingForm(
        user=main_user,
        today=TODAY,
        data={
            "date": posted,
            "price": "10",
            "account": a.pk,
            "saving_type": t.pk,
        },
    )

    assert form.errors == errors


@pytest.mark.parametrize(
    "posted, errors",
    [
        pytest.param(
            {"price": "", "fee": ""},
            {"price": [NO_AMOUNT], "fee": [NO_AMOUNT]},
            id="empty",
        ),
        pytest.param(
            {"price": "0", "fee": "0"},
            {"price": [NO_AMOUNT], "fee": [NO_AMOUNT]},
            id="zero",
        ),
        pytest.param(
            {"price": "-10", "fee": ""}, {"price": [at_least(0)]}, id="negative_price"
        ),
        pytest.param(
            {"price": "", "fee": "-10"}, {"fee": [at_least(0)]}, id="negative_fee"
        ),
    ],
)
def test_saving_price_and_fee_need_a_positive_one(main_user, posted, errors):
    a = AccountFactory()
    t = SavingTypeFactory()

    form = SavingForm(
        user=main_user,
        today=TODAY,
        data={
            "date": "2000-01-01",
            "remark": "remark",
            "account": a.pk,
            "saving_type": t.pk,
            **posted,
        },
    )

    assert form.errors == errors


@pytest.mark.parametrize(
    "form_class, errors",
    [
        pytest.param(
            SavingTypeForm,
            {"title": [REQUIRED], "type": [REQUIRED], "fee_source": [REQUIRED]},
            id="saving_type",
        ),
        pytest.param(
            SavingForm,
            {
                "date": [REQUIRED],
                "price": [NO_AMOUNT],
                "fee": [NO_AMOUNT],
                "account": [REQUIRED],
                "saving_type": [REQUIRED],
            },
            id="saving",
        ),
    ],
)
def test_form_blank_data_requires(main_user, form_class, errors):
    form = form_class(user=main_user, today=TODAY, data={})

    assert form.errors == errors


def _saving_type_data(second_user, title):
    return {
        "journal": second_user.journal.pk,
        "title": title,
        "closed": "",
        "type": "funds",
        "fee_source": "investment",
    }


@pytest.mark.parametrize("editing", [False, True], ids=["create", "edit"])
def test_saving_type_ignores_a_posted_journal(main_user, second_user, editing):
    obj = (
        SavingTypeFactory(title="Mine", journal=main_user.journal) if editing else None
    )

    form = SavingTypeForm(
        user=main_user,
        today=TODAY,
        instance=obj,
        data=_saving_type_data(second_user, "Mine"),
    )

    assert form.is_valid()

    assert form.save().journal == main_user.journal


@pytest.mark.parametrize("field", ["account", "saving_type"])
def test_saving_rejects_a_fund_or_account_of_another_journal(
    main_user, second_user, field
):
    data = {
        "date": "1999-01-01",
        "price": 0.01,
        "account": AccountFactory(title="Mine", journal=main_user.journal).pk,
        "saving_type": SavingTypeFactory(title="Mine", journal=main_user.journal).pk,
    }
    foreign = {
        "account": AccountFactory(title="Theirs", journal=second_user.journal),
        "saving_type": SavingTypeFactory(title="Theirs", journal=second_user.journal),
    }
    data[field] = foreign[field].pk

    form = SavingForm(user=main_user, today=TODAY, data=data)

    assert form.errors == {field: [INVALID_CHOICE]}
