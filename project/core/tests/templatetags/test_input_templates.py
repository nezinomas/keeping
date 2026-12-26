import re

import pytest
from django import forms

from ..utils import (
    field_errors,
    hook,
    hooks_of,
    not_a_choice,
    render_cotton,
    split_class,
)


class PageForm(forms.Form):
    text = forms.CharField()
    select = forms.ChoiceField(choices=[("a", "A")])
    checkbox = forms.BooleanField()
    checkbox_list = forms.MultipleChoiceField(
        choices=[("a", "A")], widget=forms.CheckboxSelectMultiple
    )
    file = forms.FileField()
    sum_price = forms.FloatField()


@pytest.mark.parametrize(
    "component",
    ["text", "select", "checkbox", "checkbox_list", "file", "sum_price"],
)
def test_an_input_given_no_field_draws_none_from_the_page(component):
    # a form view's page context holds a bound `field` of its own
    content = render_cotton(f"<c-input-{component} />", field=PageForm()[component])

    assert not re.search(rf'<(input|select)[^>]*name="{component}"', content)


def test_a_file_input_reads_no_file_chosen_until_one_is():
    content = render_cotton('<c-input-file :field="field" />', field=PageForm()["file"])

    actual = re.findall(
        rf"<span\b(?=[^>]*\s{hook('file-input__name')})([^>]*)>([^<]*)</span>",
        content,
    )
    assert [(split_class(attrs)[1], text) for attrs, text in actual] == [
        (
            ' data-empty="Failas nepasirinktas" x-text="name || $el.dataset.empty"',
            "Failas nepasirinktas",
        )
    ]


def test_a_select_input_sits_in_its_select_wrapper():
    content = render_cotton(
        '<c-input-select :field="field" />', field=PageForm()["select"]
    )

    wrapped = rf'<div {hook("select-wrapper")}>\s*<select\b[^>]*\bname="select"'
    assert len(re.findall(wrapped, content)) == 1


class SavedFile:
    url = "/media/1/bill.pdf"

    def __str__(self):
        return "bill.pdf"


@pytest.mark.parametrize(
    "required, clear",
    [
        pytest.param(True, [], id="required"),
        pytest.param(
            False,
            [("file-clear", "file-clear_id", "file-clear_id", "Išvalyti")],
            id="optional",
        ),
    ],
)
def test_a_file_input_links_its_current_file(required, clear):
    form = PageForm(initial={"file": SavedFile()})
    form.fields["file"].required = required

    content = render_cotton('<c-input-file :field="field" />', field=form["file"])

    actual = (
        re.findall(
            rf"<span {hook('input-group-text')}>([^<]*)</span>\s*"
            rf'<div {hook("form-control")}>\s*<a href="([^"]*)">([^<]*)</a>',
            content,
        ),
        re.findall(
            r'<input\b(?=[^>]*\stype="checkbox")'
            r'(?=[^>]*\sname="([^"]*)")(?=[^>]*\sid="([^"]*)")[^>]*>\s*'
            r'<label for="([^"]*)">\s*([^<]*?)\s*</label>',
            content,
        ),
    )
    assert actual == ([("Šiuo metu", "/media/1/bill.pdf", "bill.pdf")], clear)


# the classes that tell each input component's markup apart
INPUT_HOOKS = (
    "item-price",
    "form-check",
    "file-input",
    "form-control",
    "form-select",
    "form-check-input",
    "visually-hidden",
)


@pytest.mark.parametrize(
    "fields, hooks",
    [
        pytest.param(
            {"total_sum": forms.CharField()},
            [("item-price",), ("form-control",)],
            id="total_sum",
        ),
        pytest.param(
            {
                "secret": forms.CharField(widget=forms.HiddenInput),
                "title": forms.CharField(),
            },
            [("secret",), ("form-control",)],
            id="hidden-and-text",
        ),
        pytest.param(
            {"pick": forms.ChoiceField(choices=[("a", "A")])},
            [("form-select",)],
            id="select",
        ),
        pytest.param(
            {"done": forms.BooleanField()},
            [("form-check",), ("form-check-input",)],
            id="checkbox",
        ),
        pytest.param(
            {
                "picks": forms.MultipleChoiceField(
                    choices=[("a", "A"), ("b", "B")],
                    widget=forms.CheckboxSelectMultiple,
                )
            },
            [("form-check",), ("form-check-input",)] * 2,
            id="checkbox_list",
        ),
        pytest.param(
            {"doc": forms.FileField()},
            [("file-input",), ("visually-hidden",)],
            id="file",
        ),
    ],
)
def test_the_form_body_draws_each_field_with_its_input(fields, hooks):
    form = type("BodyForm", (forms.Form,), fields)()

    content = render_cotton('<c-form-body :form="page_form" />', page_form=form)

    assert drawn_inputs(content) == hooks


def drawn_inputs(content):
    """The hooked wrapper that opens each field's input, then the input itself, as
    the INPUT_HOOKS each carries; a hidden field, drawn bare, as its name."""
    marks = [mark(tag) for tag in re.findall(r"<(?:div|input|select)\b[^>]*>", content)]
    return [found for found in marks if found]


def mark(tag):
    classes = re.search(r'\sclass="([^"]*)"', tag)
    hidden = re.search(r'\stype="hidden"[^>]*\sname="([^"]*)"', tag)
    name = (hidden[1],) if hidden else ()
    return name + hooks_of(classes[1] if classes else "", *INPUT_HOOKS)


INVALID = 'aria-invalid="true"'


class PicksForm(forms.Form):
    picks = forms.MultipleChoiceField(
        choices=[("7", "Food & drink"), ("9", "Fuel")],
        label=False,
        widget=forms.CheckboxSelectMultiple,
    )


def drawn_boxes(content):
    """(type, name, value, id, class hooks, states) of each `<input>`, an attribute it
    lacks as ""."""
    return [
        (
            *(
                "".join(re.findall(rf'\s{name}="([^"]*)"', tag))
                for name in ("type", "name", "value", "id")
            ),
            split_class(tag, "form-check-input", "is-invalid")[0],
            re.findall(r'\s(checked|aria-invalid="true")(?=[\s>])', tag),
        )
        for tag in re.findall(r"<input\b[^>]*>", content)
    ]


def test_a_checkbox_list_ticks_its_chosen_values():
    form = PicksForm(initial={"picks": ["9"]})

    content = render_cotton('<c-form-body :form="page_form" />', page_form=form)

    labels = re.findall(r'<label\b[^>]*\sfor="([^"]*)"[^>]*>\s*([^<]*?)\s*<', content)
    assert (drawn_boxes(content), labels) == (
        [
            ("checkbox", "picks", "7", "id_picks_0", ("form-check-input",), []),
            (
                "checkbox",
                "picks",
                "9",
                "id_picks_1",
                ("form-check-input",),
                ["checked"],
            ),
        ],
        [("id_picks_0", "Food &amp; drink"), ("id_picks_1", "Fuel")],
    )


def test_a_refused_checkbox_list_shows_its_error_alone():
    form = PicksForm(data={"picks": ["7", "8"]})

    content = render_cotton('<c-form-body :form="page_form" />', page_form=form)

    assert (field_errors(content), drawn_boxes(content)) == (
        [("picks", not_a_choice(8))],
        [
            (
                "checkbox",
                "picks",
                "7",
                "id_picks_0",
                ("form-check-input",),
                ["checked", INVALID],
            ),
            ("checkbox", "picks", "9", "id_picks_1", ("form-check-input",), [INVALID]),
        ],
    )


def test_a_prefixed_checkbox_list_draws_its_fields_id_and_names():
    form = PicksForm(prefix="a")

    content = render_cotton(
        '<c-input-checkbox-list :field="field" />', field=form["picks"]
    )

    lists = re.findall(rf'<div id="([^"]*)" {hook("checkbox-list")}>', content)
    names = [name for _, name, *_ in drawn_boxes(content)]
    assert (lists, names) == (["id_a-picks"], ["a-picks", "a-picks"])


def test_another_fields_error_leaves_a_checkbox_list_valid():
    class TitledForm(PicksForm):
        title = forms.CharField()

    form = TitledForm(data={"picks": ["9"], "title": ""})

    content = render_cotton('<c-form-body :form="page_form" />', page_form=form)

    states = [states for *_, states in drawn_boxes(content)]
    assert states == [[], ["checked"], [INVALID]]
