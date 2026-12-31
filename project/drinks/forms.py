import re

from django import forms
from django.core.validators import MaxValueValidator, MinValueValidator
from django.template.loader import render_to_string
from django.utils.translation import gettext as _

from ..core.lib.date import set_date_with_user_year
from ..core.lib.form_fields import (
    TWO_DECIMALS,
    CommaFloatField,
    MaxQuantityValidator,
    date_field,
    pin,
)
from ..core.lib.form_widgets import YearPickerWidget
from ..core.mixins.forms import OneTargetAYearMixin, UserTodayMixin, YearBetweenMixin
from .lib.drink_quantity import DrinkQuantity
from .lib.drinks_options import MAX_BOTTLES
from .models import Drink, DrinkTarget
from .services.model_services import DrinkModelService, DrinkTargetModelService

# 1.500 may be a thousand and a half: the page groups thousands so
MAY_BE_THOUSANDS = re.compile(r"\+?0*[1-9]\d{0,2}[.,]\d{3}")

# of the figure typed, be it pieces, millilitres or Std Av
QUANTITY_MAX = 10_000


class QuantityField(CommaFloatField):
    default_validators = [MaxQuantityValidator(QUANTITY_MAX)]

    def prepare_value(self, value):
        # a stored 1.125 opens as 1.1250, or its edit would refuse its own text
        if isinstance(value, float) and MAY_BE_THOUSANDS.fullmatch(str(value)):
            return f"{value:.4f}"

        return super().prepare_value(value)

    def to_python(self, value):
        if isinstance(value, str):
            typed = re.sub(r"[\s€]", "", value)
            if MAY_BE_THOUSANDS.fullmatch(typed):
                raise forms.ValidationError(TWO_DECIMALS, code="decimals")

        return super().to_python(value)


class DrinkForm(UserTodayMixin, YearBetweenMixin, forms.ModelForm):
    class Meta:
        model = Drink
        fields = ["user", "date", "stdav", "option"]

        field_classes = {"stdav": QuantityField}

    field_order = ["date", "option", "stdav"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.date_field_settings()
        pin(self.fields["user"], self.user)
        self.translations()

        self.recalculate_stdav_on_opening_form()

    def date_field_settings(self):
        date_field(self.fields["date"], self.user, self.today)

    def translations(self):
        self.fields["date"].label = _("Date")
        self.fields["option"].label = _("Drink type")
        self.fields["stdav"].label = _("Quantity")

        self.fields["stdav"].help_text = render_to_string(
            "drinks/includes/drink_quantity_help.html", {"cnt": MAX_BOTTLES}
        )

    def recalculate_stdav_on_opening_form(self):
        if not self.instance.pk:
            return

        self.initial["stdav"] = self.instance.amount.value

    def clean(self):
        cleaned_data = super().clean()

        drink_type_input = cleaned_data.get("option")
        stdav_input = cleaned_data.get("stdav")

        if drink_type_input and stdav_input is not None:
            amount = DrinkQuantity.from_input(stdav_input, drink_type_input)
            cleaned_data["stdav"] = amount.stdav
            self.instance.converted_from_ml = amount.is_volume

        return cleaned_data


class QuickAddForm(DrinkForm):
    @classmethod
    def from_post(cls, post, user, today) -> "QuickAddForm":
        return cls(
            data={
                "user": user.pk,
                "date": post.get("date") or set_date_with_user_year(user, today),
                "option": post.get("option") or user.drink_type,
                # the bar labels the box quantity; the model stores Std Av
                "stdav": post.get("quantity", ""),
            },
            user=user,
            today=today,
        )

    @property
    def refusal(self) -> str:
        """Why an invalid form was refused, in one line."""
        # the validator's own words name a least amount in Std Av, whatever was typed
        if self.has_error("stdav", "min_value") or self.has_error("stdav", "required"):
            return _("Quantity must be greater than zero.")

        if "stdav" in self.errors:
            return self.errors["stdav"][0]

        return next(iter(self.errors.values()))[0]


class DrinkTargetForm(UserTodayMixin, OneTargetAYearMixin, forms.ModelForm):
    target_service = DrinkTargetModelService

    class Meta:
        model = DrinkTarget
        fields = ["user", "year", "drink_type", "quantity"]

        widgets = {
            "year": YearPickerWidget(),
        }
        field_classes = {"quantity": QuantityField}

    field_order = ["year", "drink_type", "quantity"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["year"].initial = self.user.selected_year()
        # stored in Std Av, edited as the volume the user typed
        if self.instance.pk:
            self.initial["quantity"] = self.instance.amount.value

        pin(self.fields["user"], self.user)

        self.translations()

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        # a set Limit cannot carry 0 (DailyLimit raises)
        if quantity <= 0:
            raise forms.ValidationError(_("Quantity must be greater than zero."))

        return quantity

    def translations(self):
        self.fields["year"].label = _("Year")
        self.fields["quantity"].label = _("Quantity")
        self.fields["drink_type"].label = _("Drink type")

        self.fields["quantity"].help_text = render_to_string(
            "drinks/includes/drink_target_quantity_help.html"
        )


def year_field() -> forms.IntegerField:
    return forms.IntegerField(
        validators=[MinValueValidator(1974), MaxValueValidator(2100)]
    )


def add_no_records_errors(
    form: forms.Form, fields: tuple[str, ...], years: list[int]
) -> None:
    for field in fields:
        year = form.cleaned_data.get(field)
        if year not in years and not form.errors.get(field):
            form.add_error(field, _("No records in %(year)s.") % {"year": year})


class TypicalYearForm(UserTodayMixin, forms.Form):
    year_from = year_field()
    year_to = year_field()

    field_order = ["year_from", "year_to"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # one query, read twice: the years propose the defaults here and decide
        # what is a real year in clean()
        self._years = DrinkModelService(self.user).years(self.today)

        self.fields["year_from"].label = ""
        self.fields["year_to"].label = ""

        if self._years:
            self.fields["year_from"].initial = self._years[0]
            self.fields["year_to"].initial = self._years[-1]

    def clean(self):
        cleaned = super().clean()

        add_no_records_errors(self, ("year_from", "year_to"), self._years)

        # read after the check above: a refused year has left cleaned_data, so it
        # keeps its own error alone
        year_from = cleaned.get("year_from")
        year_to = cleaned.get("year_to")

        # a reversed range is a mistake to report, not one to correct: swapping
        # it would caption the chart with a range the user never asked for
        if year_from and year_to and year_from > year_to:
            self.add_error("year_from", _("Years must be in order"))

        return cleaned


class DrinkCompareForm(UserTodayMixin, forms.Form):
    year1 = year_field()
    year2 = year_field()

    field_order = ["year1", "year2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["year1"].label = ""
        self.fields["year2"].label = ""

        # the header's year, which can be one that has not started yet
        self.fields["year2"].initial = self.user.selected_year()

    def clean(self):
        cleaned = super().clean()

        add_no_records_errors(
            self, ("year1", "year2"), DrinkModelService(self.user).years(self.today)
        )

        # read after the check above, as TypicalYearForm does
        year1 = cleaned.get("year1")
        year2 = cleaned.get("year2")

        msg_different = _("Years must be different")
        if year1 and year1 == year2:
            self.add_error("year1", msg_different)
            self.add_error("year2", msg_different)

        return cleaned
