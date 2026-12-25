from django.core.validators import (
    MaxValueValidator,
    MinLengthValidator,
    MinValueValidator,
)
from django.db import models

from ..core.lib.balance_rows import FIRST_ROW_YEAR, LAST_ROW_YEAR
from ..core.validators import validate_title_characters
from ..expenses.models import ExpenseType
from ..incomes.models import IncomeType
from ..journals.models import Journal
from ..savings.models import SavingType

YEAR_VALIDATORS = [MinValueValidator(FIRST_ROW_YEAR), MaxValueValidator(LAST_ROW_YEAR)]


class Plan(models.Model):
    year = models.PositiveIntegerField(validators=YEAR_VALIDATORS)
    month = models.PositiveIntegerField()
    price = models.PositiveIntegerField()

    class Meta:
        abstract = True


class IncomePlan(Plan):
    income_type = models.ForeignKey(IncomeType, on_delete=models.CASCADE)
    journal = models.ForeignKey(
        Journal, on_delete=models.CASCADE, related_name="income_plans"
    )

    def __str__(self):
        return f"{self.year}/{self.income_type.title}"

    class Meta:
        ordering = ["income_type"]
        unique_together = ("year", "month", "income_type", "journal")


class ExpensePlan(Plan):
    expense_type = models.ForeignKey(ExpenseType, on_delete=models.CASCADE)
    journal = models.ForeignKey(
        Journal, on_delete=models.CASCADE, related_name="expense_plans"
    )

    def __str__(self):
        return f"{self.year}/{self.expense_type.title}"

    class Meta:
        ordering = ["expense_type"]
        unique_together = ("year", "month", "expense_type", "journal")


class SavingPlan(Plan):
    saving_type = models.ForeignKey(SavingType, on_delete=models.CASCADE)
    journal = models.ForeignKey(
        Journal, on_delete=models.CASCADE, related_name="saving_plans"
    )

    def __str__(self):
        return f"{self.year}/{self.saving_type.title}"

    class Meta:
        ordering = ["saving_type"]
        unique_together = ("year", "month", "saving_type", "journal")


class DayPlan(Plan):
    journal = models.ForeignKey(
        Journal, on_delete=models.CASCADE, related_name="day_plans"
    )

    def __str__(self):
        return f"{self.year}"

    class Meta:
        ordering = ["year"]
        unique_together = ("year", "month", "journal")


class NecessaryPlan(Plan):
    title = models.CharField(
        max_length=100, validators=[MinLengthValidator(3), validate_title_characters]
    )
    expense_type = models.ForeignKey(ExpenseType, on_delete=models.CASCADE)
    journal = models.ForeignKey(
        Journal, on_delete=models.CASCADE, related_name="necessary_plans"
    )

    def __str__(self):
        return f"{self.year}/{self.title}"

    class Meta:
        ordering = ["year", "expense_type", "title", "month"]
        unique_together = ("year", "month", "title", "expense_type", "journal")
