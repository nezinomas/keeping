from django import forms
from django.utils.translation import gettext as _

from .balance_rows import FIRST_ROW_YEAR, LAST_ROW_YEAR


class DatePickerWidget(forms.DateInput):
    def __init__(self, attrs=None):
        default_attrs = {
            "class": "date-picker",
            "placeholder": " ",
        }
        if attrs:
            default_attrs |= attrs
        super().__init__(attrs=default_attrs, format="%Y-%m-%d")


class YearPickerWidget(forms.TextInput):
    def __init__(self, attrs=None):
        default_attrs = {
            "class": "year-picker",
            "placeholder": " ",
            "data-min-year": FIRST_ROW_YEAR,
            "data-max-year": LAST_ROW_YEAR,
        }
        if attrs:
            default_attrs |= attrs
        super().__init__(attrs=default_attrs)

    def build_attrs(self, base_attrs, extra_attrs=None):
        # year-picker.js's words, read as the form is drawn: its class is built once,
        # in whatever language loads it
        words = {
            "data-clear": _("Clear"),
            "data-clear-selection": _("Clear selection"),
            "data-previous": _("Previous years"),
            "data-next": _("Next years"),
            # the picker puts each year in
            "data-year": _("%(year)s year") % {"year": "{year}"},
        }
        return super().build_attrs(words | base_attrs, extra_attrs)


class DecimalCommaWidget(forms.TextInput):
    # text because a number input drops the comma instead of rejecting it, and
    # keyup because x-model binds on input and writes its value back over this
    def __init__(self, attrs=None):
        default_attrs = {
            "inputmode": "decimal",
            # a phone treats a text input as prose, and autocorrect rewrites it
            "autocomplete": "off",
            "spellcheck": "false",
            # a second mark stays: cut, "1.500,50" would save as 1,50 unsaid
            "@keyup": "$el.value = $el.value.replace(/,/g, '.')"
            ".replace(/[^0-9.]/g, '')",
        }
        if attrs:
            default_attrs |= attrs
        super().__init__(attrs=default_attrs)
