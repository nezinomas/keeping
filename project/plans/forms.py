from django import forms
from django.db import transaction
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from ..core.lib.convert_price import PriceToCentsFormMixin, int_cents_to_float
from ..core.lib.date import monthnames
from ..core.lib.form_fields import CommaFloatField
from ..core.lib.form_widgets import YearPickerWidget
from ..core.lib.translation import month_names
from ..core.mixins.forms import ClosedYearMixin, UserTodayMixin
from ..expenses.services.model_services import ExpenseTypeModelService
from ..incomes.services.model_services import IncomeTypeModelService
from ..savings.forms import FUND_CLOSED
from ..savings.services.model_services import SavingTypeModelService
from .models import (
    YEAR_VALIDATORS,
    DayPlan,
    ExpensePlan,
    IncomePlan,
    NecessaryPlan,
    SavingPlan,
)
from .services.model_services import (
    DayPlanModelService,
    ExpensePlanModelService,
    IncomePlanModelService,
    NecessaryPlanModelService,
    SavingPlanModelService,
)

MONTH_FIELD_KWARGS = {"min_value": 0.01, "required": False}

COPY_PLANS = {
    "income": {
        "service": IncomePlanModelService,
        "label": gettext_lazy("Incomes plans"),
    },
    "expense": {
        "service": ExpensePlanModelService,
        "label": gettext_lazy("Expenses plans"),
    },
    "saving": {
        "service": SavingPlanModelService,
        "label": gettext_lazy("Savings plans"),
    },
    "day": {"service": DayPlanModelService, "label": gettext_lazy("Day plans")},
    "necessary": {
        "service": NecessaryPlanModelService,
        "label": gettext_lazy("Plans for additional necessary expenses"),
    },
}


class CommonPlanFormMixin(UserTodayMixin, PriceToCentsFormMixin, forms.ModelForm):
    price_fields = tuple(monthnames())

    january = CommaFloatField(**MONTH_FIELD_KWARGS)
    february = CommaFloatField(**MONTH_FIELD_KWARGS)
    march = CommaFloatField(**MONTH_FIELD_KWARGS)
    april = CommaFloatField(**MONTH_FIELD_KWARGS)
    may = CommaFloatField(**MONTH_FIELD_KWARGS)
    june = CommaFloatField(**MONTH_FIELD_KWARGS)
    july = CommaFloatField(**MONTH_FIELD_KWARGS)
    august = CommaFloatField(**MONTH_FIELD_KWARGS)
    september = CommaFloatField(**MONTH_FIELD_KWARGS)
    october = CommaFloatField(**MONTH_FIELD_KWARGS)
    november = CommaFloatField(**MONTH_FIELD_KWARGS)
    december = CommaFloatField(**MONTH_FIELD_KWARGS)

    class Meta:
        widgets = {
            "year": YearPickerWidget(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._setup_year_field()
        self._translate_common_fields()

        self._load_month_prices()
        self._set_grouping_fields_readonly()

    def clean(self):
        cleaned_data = super().clean()

        if self.errors or self.instance.pk:
            return cleaned_data

        if not any(cleaned_data[month] for month in self.price_fields):
            raise forms.ValidationError(_("At least one month needs a sum."))

        year = cleaned_data["year"]
        grouping = self._grouping_data()

        if self._stored_rows(year, grouping).exists():
            self._raise_duplicate_plan_error(year, grouping)

        return cleaned_data

    def save(self):
        grouping = self._grouping_data()
        rows = self._stored_rows(self.cleaned_data["year"], grouping)
        existing = {row.month: row for row in rows}
        created, changed, emptied = [], [], []

        for month, month_name in enumerate(monthnames(), start=1):
            price = self.cleaned_data[month_name]

            if not price:
                if month in existing:
                    emptied.append(existing[month].pk)
                continue

            if month not in existing:
                created.append(self._new_row(month, price, grouping))
                continue

            row = existing[month]
            if row.price != price:
                row.price = price
                changed.append(row)

        model = self.Meta.model
        with transaction.atomic():
            model.objects.bulk_create(created)
            model.objects.bulk_update(changed, ["price"])
            model.objects.filter(pk__in=emptied).delete()

        return self.instance

    @property
    def _grouping_fields(self):
        # every field but the year is the plan's category
        return [field for field in self.Meta.fields if field != "year"]

    def _grouping_data(self):
        return {field: self.cleaned_data[field] for field in self._grouping_fields}

    def _stored_rows(self, year, grouping):
        service = self.Meta.service_class(self.user)
        return service.objects.filter(year=year, **grouping)

    def _new_row(self, month, price, grouping):
        return self.Meta.model(
            year=self.cleaned_data["year"],
            month=month,
            journal=self.user.journal,
            price=price,
            **grouping,
        )

    def _translate_common_fields(self):
        self.fields["year"].label = _("Years")

        for key, val in month_names().items():
            self.fields[key.lower()].label = val

    def _setup_year_field(self):
        self.fields["year"].initial = self.user.selected_year()

    def _load_month_prices(self):
        if not self.instance.pk:
            return

        plan = self.instance
        grouping = {field: getattr(plan, field) for field in self._grouping_fields}

        months = monthnames()
        for row in self._stored_rows(plan.year, grouping):
            # a stored 0 would fail the month field's min_value=0.01 on re-save
            if not row.price:
                continue

            self.initial[months[row.month - 1]] = int_cents_to_float(row.price)

    def _set_field_readonly(self, field_name):
        self.fields[field_name].disabled = True
        self.fields[field_name].widget.attrs["readonly"] = True

    def _set_grouping_fields_readonly(self):
        if not self.instance.pk:
            return

        self._set_field_readonly("year")

        for field_name in self._grouping_fields:
            self._set_field_readonly(field_name)

    def _duplicate_message(self, year, grouping):
        if not grouping:
            return _("Plan for %(year)s already exists.") % {"year": year}

        values = _(" and ").join(str(v) for v in grouping.values())
        return _("A plan for %(year)s with %(values)s already exists.") % {
            "year": year,
            "values": f"'{values}'",
        }

    def _raise_duplicate_plan_error(self, year, grouping):
        error_msg = self._duplicate_message(year, grouping)
        errors_dict = {"__all__": error_msg, "year": ""}
        for field in grouping:
            errors_dict[field] = ""

        raise forms.ValidationError(errors_dict)


class IncomePlanForm(CommonPlanFormMixin):
    class Meta(CommonPlanFormMixin.Meta):
        model = IncomePlan
        service_class = IncomePlanModelService

        fields = ["year", "income_type"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["income_type"].queryset = IncomeTypeModelService(self.user).items()
        self.fields["income_type"].label = _("Income type")


class ExpenseTypePlanForm(CommonPlanFormMixin):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["expense_type"].queryset = ExpenseTypeModelService(
            self.user
        ).items()
        self.fields["expense_type"].label = _("Expense type")


class ExpensePlanForm(ExpenseTypePlanForm):
    class Meta(CommonPlanFormMixin.Meta):
        model = ExpensePlan
        service_class = ExpensePlanModelService

        fields = ["year", "expense_type"]


class SavingPlanForm(ClosedYearMixin, CommonPlanFormMixin):
    closed_fields = {"saving_type": (FUND_CLOSED, "saving_type")}

    class Meta(CommonPlanFormMixin.Meta):
        model = SavingPlan
        service_class = SavingPlanModelService

        fields = ["year", "saving_type"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["saving_type"].queryset = self._funds()
        self.fields["saving_type"].label = _("Saving type")

    def clean(self):
        cleaned_data = super().clean()

        if self.errors or self.instance.pk:
            return cleaned_data

        self.add_errors_if_closed_before(cleaned_data["year"])

        return cleaned_data

    def _funds(self):
        service = SavingTypeModelService(self.user)
        if not self.instance.pk:
            return service.items()

        # the edit locks the plan's own Fund, which may be closed
        return service.objects.filter(pk=self.instance.saving_type_id)


class DayPlanForm(CommonPlanFormMixin):
    class Meta(CommonPlanFormMixin.Meta):
        model = DayPlan
        service_class = DayPlanModelService

        fields = ["year"]


class NecessaryPlanForm(ExpenseTypePlanForm):
    class Meta(CommonPlanFormMixin.Meta):
        model = NecessaryPlan
        service_class = NecessaryPlanModelService

        fields = ["year", "expense_type", "title"]


class CopyPlanForm(UserTodayMixin, forms.Form):
    year_from = forms.IntegerField(
        widget=YearPickerWidget(),
        validators=YEAR_VALIDATORS,
    )
    year_to = forms.IntegerField(
        widget=YearPickerWidget(),
        validators=YEAR_VALIDATORS,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._setup_initial_values()
        self._translate_fields()
        self._add_copy_checkboxes()

    def clean(self):
        cleaned_data = super().clean()

        if self.errors:
            return cleaned_data

        kinds = self._selected_kinds()
        if not kinds:
            raise forms.ValidationError(_("At least one plan needs to be selected."))

        self._validate_copy_operation(
            kinds, cleaned_data["year_from"], cleaned_data["year_to"]
        )

        return cleaned_data

    @transaction.atomic
    def save(self):
        year_from = self.cleaned_data["year_from"]
        year_to = self.cleaned_data["year_to"]

        for kind in self._selected_kinds():
            service = COPY_PLANS[kind]["service"](self.user)
            source_rows = list(service.year(year_from))

            for obj in source_rows:
                obj.pk = None
                obj.year = year_to

            service.objects.bulk_create(source_rows)

    def _setup_initial_values(self):
        self.fields["year_from"].initial = self.today.year
        self.fields["year_to"].initial = self.today.year + 1

    def _translate_fields(self):
        self.fields["year_from"].label = _("Copy from")
        self.fields["year_to"].label = _("Copy to")

    def _add_copy_checkboxes(self):
        for kind, plan in COPY_PLANS.items():
            self.fields[kind] = forms.BooleanField(
                required=False, label=plan["label"], initial=True
            )

    def _selected_kinds(self):
        return [kind for kind in COPY_PLANS if self.cleaned_data[kind]]

    def _validate_copy_operation(self, kinds, year_from, year_to):
        errors = {}
        msg_empty = _("There is nothing to copy.")
        msg_exists = _("%(year)s year already has plans.") % {"year": year_to}

        for kind in kinds:
            service = COPY_PLANS[kind]["service"](self.user)

            if not service.year(year_from).exists():
                errors.setdefault(kind, []).append(msg_empty)

            if service.year(year_to).exists():
                errors.setdefault(kind, []).append(msg_exists)

        if errors:
            raise forms.ValidationError(errors)
