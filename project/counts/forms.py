from django import forms
from django.utils.translation import gettext as _
from django.utils.translation import pgettext

from ..core.lib.form_fields import (
    CommaFloatField,
    MaxQuantityValidator,
    date_field,
    pin,
)
from ..core.mixins.forms import UserTodayMixin, YearBetweenMixin
from .models import Count, CountType
from .services.model_services import CountTypeModelService

QUANTITY_MAX = 100


class QuantityField(CommaFloatField):
    default_validators = [MaxQuantityValidator(QUANTITY_MAX)]


class CountForm(UserTodayMixin, YearBetweenMixin, forms.ModelForm):
    class Meta:
        model = Count
        fields = ["user", "date", "quantity", "count_type"]

        field_classes = {"quantity": QuantityField}

    field_order = ["date", "count_type", "quantity"]

    def __init__(self, *args, **kwargs):
        self.counter_pk = kwargs.pop("counter_pk", 0)

        super().__init__(*args, **kwargs)

        self._initial_fields_values()
        self._overwrite_default_queries()
        self._translate_fields()

    def _initial_fields_values(self):
        date_field(self.fields["date"], self.user, self.today)
        self.fields["quantity"].initial = 1

        if self.counter_pk:
            obj = (
                CountTypeModelService(self.user)
                .objects.filter(pk=self.counter_pk)
                .first()
            )
            self.fields["count_type"].initial = obj

        pin(self.fields["user"], self.user)

    def _overwrite_default_queries(self):
        self.fields["count_type"].queryset = CountTypeModelService(self.user).items()

    def _translate_fields(self):
        self.fields["date"].label = _("Date")
        self.fields["quantity"].label = _("Quantity")
        self.fields["count_type"].label = pgettext("counter form", "Counter")


class CountTypeForm(UserTodayMixin, forms.ModelForm):
    class Meta:
        model = CountType
        fields = ["user", "title"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        pin(self.fields["user"], self.user)

        self.fields["title"].label = _("Title")
