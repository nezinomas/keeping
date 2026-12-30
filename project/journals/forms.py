import contextlib
import json
from json.decoder import JSONDecodeError

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from ..core.mixins.forms import UserTodayMixin
from ..core.nav_sections import NAV_SECTIONS
from ..expenses.services.model_services import ExpenseTypeModelService
from .models import Journal


def pks_json(choices):
    return json.dumps(list(choices.values_list("pk", flat=True)))


class SettingsForm(UserTodayMixin, forms.Form):
    lang = forms.ChoiceField(choices=settings.LANGUAGES)
    title = forms.CharField(validators=Journal._meta.get_field("title").validators)
    choices = forms.ModelMultipleChoiceField(
        queryset=None, widget=forms.CheckboxSelectMultiple, required=False
    )
    savings = forms.BooleanField(required=False)
    # a ticked section stands in the main menu's first group
    menu = forms.MultipleChoiceField(
        choices=[(section.key, section.name) for section in NAV_SECTIONS],
        widget=forms.CheckboxSelectMultiple,
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        journal = self.user.journal

        self.fields["choices"].queryset = ExpenseTypeModelService(self.user).objects

        checked_expenses = []
        with contextlib.suppress(JSONDecodeError):
            checked_expenses = json.loads(journal.unnecessary_expenses)

        self.initial = {
            "lang": journal.lang,
            "title": journal.title,
            "choices": checked_expenses,
            "savings": journal.unnecessary_savings,
            "menu": self._sections_without(self.user.menu_sometimes),
        }

        self.fields["lang"].label = _("Journal language")
        self.fields["title"].label = _("Journal title")
        self.fields["choices"].label = False
        self.fields["savings"].label = _("Savings")
        self.fields["menu"].label = False

    @staticmethod
    def _sections_without(keys):
        return [section.key for section in NAV_SECTIONS if section.key not in keys]

    def clean_choices(self):
        choices = self.cleaned_data["choices"]

        column = Journal._meta.get_field("unnecessary_expenses")
        if len(pks_json(choices)) > column.max_length:
            raise ValidationError(_("Too many expense types selected."))

        return choices

    def clean(self):
        cleaned = super().clean()

        # the redraw would leave the focus on the button, a screen below the error
        refused = [name for name in self.fields if name in self.errors]
        if refused:
            self.fields[refused[0]].widget.attrs["autofocus"] = True

        return cleaned

    def save(self):
        journal = self.user.journal

        journal.lang = self.cleaned_data["lang"]
        journal.title = self.cleaned_data["title"]
        journal.unnecessary_expenses = pks_json(self.cleaned_data["choices"])
        journal.unnecessary_savings = self.cleaned_data["savings"]

        self.user.menu_sometimes = self._sections_without(self.cleaned_data["menu"])

        with transaction.atomic():
            journal.save()
            self.user.save(update_fields=["menu_sometimes"])
