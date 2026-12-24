from datetime import date

import pytest

from ....accounts.tests.factories import AccountFactory
from ... import models
from ...services.model_services import (
    ExpenseKeywordModelService,
    ExpenseModelService,
    ExpenseTypeModelService,
)
from .. import factories


@pytest.mark.django_db
class TestExpenseService:
    @pytest.fixture
    def service(self, main_user):
        return ExpenseModelService(main_user)

    def test_expenses_list_structure_and_values(self, service):
        obj = factories.ExpenseFactory(
            price=120050,
            attachment="receipt.pdf",
            remark="Test Remark",
            quantity=10,
            exception=True,
        )
        qs = models.Expense.objects.all()

        actual = list(service.expenses_list(qs))

        assert actual == [
            {
                "id": obj.pk,
                "date": date(1999, 1, 1),
                "account__title": "Account1",
                "expense_type__pk": obj.expense_type.pk,
                "expense_type__title": "Expense Type",
                "expense_name__title": "Expense Name",
                "quantity": 10,
                "price": 120050,
                "remark": "Test Remark",
                "attachment": "receipt.pdf",
                "exception": True,
                "price_str": "1.200,50",
                "is_pdf": True,
            }
        ]

    def test_expenses_list_pdf_detection_vs_image(self, service):
        factories.ExpenseFactory(
            date=date(2025, 1, 2), attachment="contract.pdf", price=100
        )
        factories.ExpenseFactory(
            date=date(2025, 1, 1), attachment="photo.pdf.jpg", price=100
        )

        actual = service.expenses_list(models.Expense.objects.all())

        assert {a["attachment"]: a["is_pdf"] for a in actual} == {
            "contract.pdf": True,
            "photo.pdf.jpg": False,
        }

    def test_expenses_list_ordering(self, service):
        # titles follow the ids of their types, names and rows neither up nor down,
        # and no more the price, account and `valid_for` numbered with the rows
        # a slug drops the "&", which sorts first in a title
        rows = [
            (date(2025, 1, 1), "Type B", "Name 0"),
            (date(2025, 1, 1), "Type &Z", "Name 2"),
            (date(2025, 1, 1), "Type &Z", "Name &9"),
            (date(2025, 1, 1), "Type &Z", "Name 3"),
            (date(2025, 1, 1), "Type C", "Name 0"),
            (date(2000, 1, 1), "Type &Z", "Name &9"),
        ]
        for number, (when, type_title, name) in enumerate(rows, start=1):
            expense_type = factories.ExpenseTypeFactory(title=type_title)
            factories.ExpenseFactory(
                date=when,
                price=number,
                account=AccountFactory(title=f"Account{number}"),
                expense_type=expense_type,
                expense_name=factories.ExpenseNameFactory(
                    title=name, parent=expense_type, valid_for=number
                ),
            )

        actual = service.expenses_list(models.Expense.objects.all())

        assert [
            (a["date"].year, a["expense_type__title"], a["expense_name__title"])
            for a in actual
        ] == [
            (2025, "Type &Z", "Name &9"),
            (2025, "Type &Z", "Name 2"),
            (2025, "Type &Z", "Name 3"),
            (2025, "Type B", "Name 0"),
            (2025, "Type C", "Name 0"),
            (2000, "Type &Z", "Name &9"),
        ]

    def test_expenses_list_ties_run_newest_first(self, service):
        # `items()` filters by journal, and SQLite lists its ties oldest first by itself
        older = factories.ExpenseFactory(price=1)
        middle = factories.ExpenseFactory(price=3)
        newest = factories.ExpenseFactory(price=2)

        actual = service.expenses_list(service.items())

        assert [a["id"] for a in actual] == [newest.pk, middle.pk, older.pk]


@pytest.mark.django_db
def test_expense_keyword_items_other_journal(main_user, second_user):
    other_name = factories.ExpenseNameFactory(
        parent=factories.ExpenseTypeFactory(
            title="Buitinės", journal=second_user.journal
        )
    )
    factories.ExpenseKeywordFactory(journal=main_user.journal, keyword="jogurt")
    factories.ExpenseKeywordFactory(journal=main_user.journal, keyword="kefyr")
    factories.ExpenseKeywordFactory(
        journal=second_user.journal, keyword="banan", expense_name=other_name
    )

    actual = ExpenseKeywordModelService(main_user).items()

    assert sorted(a.keyword for a in actual) == ["jogurt", "kefyr"]


@pytest.mark.django_db
def test_expense_keyword_year_same_titled_names_in_other_types(main_user):
    maistas = factories.ExpenseTypeFactory(title="Maistas", journal=main_user.journal)
    buitines = factories.ExpenseTypeFactory(title="Buitinės", journal=main_user.journal)
    old_kita = factories.ExpenseNameFactory(
        title="Kita", parent=maistas, valid_for=2024
    )
    kita = factories.ExpenseNameFactory(title="Kita", parent=buitines)
    factories.ExpenseKeywordFactory(
        journal=main_user.journal, keyword="duon", expense_name=old_kita
    )
    factories.ExpenseKeywordFactory(
        journal=main_user.journal, keyword="servet", expense_name=kita
    )

    actual = ExpenseKeywordModelService(main_user).year(2026)

    assert [(k.keyword, k.expense_name.parent) for k in actual] == [
        ("servet", buitines)
    ]


def test_expense_type_model_service_promises_no_year():
    assert not hasattr(ExpenseTypeModelService, "year")
