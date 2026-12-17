from django import forms
from django.contrib.auth.models import Group
from django.template.loader import render_to_string

from .utils import PICK


def test_blank_choice_label_is_translated():
    field = forms.ModelChoiceField(queryset=Group.objects.none())

    assert str(field.empty_label) == PICK


def test_dropdown_blank_option_matches_form_blank_choice():
    actual = render_to_string("core/dropdown.html", {"object_list": []})

    assert f'<option value="">{PICK}</option>' in actual
