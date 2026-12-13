from importlib import import_module

import pytest
from django.apps import apps

from ..models import Journal
from .factories import JournalFactory

pytestmark = pytest.mark.django_db

migration = import_module(
    "project.journals.migrations.0005_unnecessary_expenses_never_null"
)


def test_a_blank_unnecessary_expenses_becomes_an_empty_list():
    blank = JournalFactory(title="Blank", unnecessary_expenses="")
    marked = JournalFactory(title="Marked", unnecessary_expenses="[3]")

    migration.blank_to_empty_list(apps, None)

    actual = dict(
        Journal.objects.filter(pk__in=[blank.pk, marked.pk]).values_list(
            "title", "unnecessary_expenses"
        )
    )
    assert actual == {"Blank": "[]", "Marked": "[3]"}


def test_0005_rewrites_the_blank_rows_before_it_alters_the_column():
    actual = [
        getattr(operation, "code", type(operation).__name__)
        for operation in migration.Migration.operations
    ]

    assert actual == [migration.blank_to_empty_list, "AlterField"]
