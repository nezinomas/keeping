import re
from collections.abc import Sequence
from datetime import date

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.forms.models import ModelChoiceIterator
from django.template.defaultfilters import floatformat
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _l

from ...users.models import User
from .balance_rows import FIRST_ROW_YEAR, LAST_ROW_YEAR
from .date import set_date_with_user_year
from .form_widgets import DatePickerWidget, DecimalCommaWidget, YearPickerWidget
from .utils import int_or_zero

# in euros; a balance's column holds 21 474 836,47, so the limit leaves room beside it
MONEY_MAX = 10_000_000

TWO_DECIMALS = _l("At most two digits after the decimal comma.")


def date_field(field, user: User, today: date):
    field.widget = DatePickerWidget()
    field.initial = set_date_with_user_year(user, today)


def posted_pk(form, field: str) -> int:
    return int_or_zero(form.data.get(form.add_prefix(field)))


def pin(field, value):
    # hidden, and a posted value is ignored
    field.initial = value
    field.disabled = True
    field.widget = forms.HiddenInput()


class CommaFloatField(forms.FloatField):
    # a Lithuanian keyboard sends the decimal separator as a comma, verbatim
    widget = DecimalCommaWidget

    def to_python(self, value):
        if isinstance(value, str):
            # float() reads "1_000" and "1e3", the page's own scripts do not
            if re.search(r"[_e]", value, re.IGNORECASE):
                raise ValidationError(self.error_messages["invalid"], code="invalid")
            # a pasted text may meet no keyup, which cleans the box the same way
            value = re.sub(r"[\s€]", "", value).replace(",", ".")

        return super().to_python(value)


class MaxQuantityValidator(MaxValueValidator):
    # the limit is a bare number: "10.000" typed back as the page groups it is a 10
    message = _l("The quantity cannot be more than %(limit_value)s.")


def validate_money(value):
    if value > MONEY_MAX:
        raise ValidationError(
            _("The amount cannot be more than %(limit)s."),
            params={"limit": floatformat(MONEY_MAX, "0g")},
        )


class MoneyField(CommaFloatField):
    default_validators = [validate_money]
    default_error_messages = {
        "decimals": TWO_DECIMALS,
    }

    def prepare_value(self, value):
        # an edit opens on the stored amount; a text is what the user typed
        if isinstance(value, float):
            return f"{value:.2f}"

        return super().prepare_value(value)

    def to_python(self, value):
        amount = super().to_python(value)
        # 1.500 may be a thousand and a half, and cents would cut a third digit unsaid
        if isinstance(value, str) and re.search(r"[.,](?:\s*\d){3}", value):
            raise ValidationError(self.error_messages["decimals"], code="decimals")

        return amount


def validate_year_between(year: int, years: Sequence[int]):
    if year not in years:
        raise ValidationError(
            _("Year must be between %(year1)s and %(year2)s"),
            params={"year1": years[0], "year2": years[-1]},
        )


def validate_close_year(year: int):
    validate_year_between(year, range(FIRST_ROW_YEAR, LAST_ROW_YEAR + 1))


class CloseYearField(forms.IntegerField):
    widget = YearPickerWidget
    default_validators = [validate_close_year]


class PreloadedModelChoiceIterator(ModelChoiceIterator):
    def __iter__(self):
        if self.field.empty_label is not None:
            yield ("", self.field.empty_label)
        for obj in self.field.preloaded_objects:
            yield self.choice(obj)

    def __len__(self):
        return len(self.field.preloaded_objects) + (self.field.empty_label is not None)

    def __bool__(self):
        return self.field.empty_label is not None or bool(self.field.preloaded_objects)


class PreloadedModelChoiceField(forms.ModelChoiceField):
    # answers from preload(), so a formset sharing one load queries once, not
    # per form; `queryset` stays set because Django requires one

    iterator = PreloadedModelChoiceIterator

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.preloaded_objects = ()
        self._by_pk = {}

    def preload(self, objects):
        self.preloaded_objects = tuple(objects)
        self._by_pk = {str(obj.pk): obj for obj in self.preloaded_objects}
        self.widget.choices = self.choices

    def to_python(self, value):
        if value in self.empty_values:
            return super().to_python(value)

        self.validate_no_null_characters(value)
        if str(value) not in self._by_pk:
            raise ValidationError(
                self.error_messages["invalid_choice"],
                code="invalid_choice",
                params={"value": value},
            )

        return self._by_pk[str(value)]
