from typing import NamedTuple

import factory

from ...core.lib.date import monthnames
from ...expenses.tests.factories import ExpenseTypeFactory
from ...incomes.tests.factories import IncomeTypeFactory
from ...journals.tests.factories import JournalFactory
from ...savings.tests.factories import SavingTypeFactory
from ..forms import (
    DayPlanForm,
    ExpensePlanForm,
    IncomePlanForm,
    NecessaryPlanForm,
    SavingPlanForm,
)
from ..models import DayPlan, ExpensePlan, IncomePlan, NecessaryPlan, SavingPlan
from ..services.model_services import (
    DayPlanModelService,
    ExpensePlanModelService,
    IncomePlanModelService,
    NecessaryPlanModelService,
    SavingPlanModelService,
)

MONTHS = monthnames()


class PlanFactory(factory.django.DjangoModelFactory):
    class Meta:
        abstract = True

    journal = factory.SubFactory(JournalFactory)
    year = 1999
    month = 1
    price = 1


class ExpensePlanFactory(PlanFactory):
    class Meta:
        model = ExpensePlan

    expense_type = factory.SubFactory(ExpenseTypeFactory)


class IncomePlanFactory(PlanFactory):
    class Meta:
        model = IncomePlan

    income_type = factory.SubFactory(IncomeTypeFactory)


class SavingPlanFactory(PlanFactory):
    class Meta:
        model = SavingPlan

    saving_type = factory.SubFactory(SavingTypeFactory)


class DayPlanFactory(PlanFactory):
    class Meta:
        model = DayPlan


class NecessaryPlanFactory(PlanFactory):
    class Meta:
        model = NecessaryPlan

    expense_type = factory.SubFactory(ExpenseTypeFactory)
    title = "other"


class PlanKind(NamedTuple):
    factory: type
    form: type
    service: type
    type_factories: dict  # grouping field -> factory of the row it points to
    extra: dict  # plain grouping values, such as a title

    @property
    def model(self):
        return self.factory._meta.model

    @property
    def grouping(self):
        return (*self.type_factories, *self.extra)


PLAN_KINDS = [
    PlanKind(
        IncomePlanFactory,
        IncomePlanForm,
        IncomePlanModelService,
        {"income_type": IncomeTypeFactory},
        {},
    ),
    PlanKind(
        ExpensePlanFactory,
        ExpensePlanForm,
        ExpensePlanModelService,
        {"expense_type": ExpenseTypeFactory},
        {},
    ),
    PlanKind(
        SavingPlanFactory,
        SavingPlanForm,
        SavingPlanModelService,
        {"saving_type": SavingTypeFactory},
        {},
    ),
    PlanKind(DayPlanFactory, DayPlanForm, DayPlanModelService, {}, {}),
    PlanKind(
        NecessaryPlanFactory,
        NecessaryPlanForm,
        NecessaryPlanModelService,
        {"expense_type": ExpenseTypeFactory},
        {"title": "Rent"},
    ),
]
