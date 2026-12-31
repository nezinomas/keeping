import re

import pytest
from django import forms

from ...lib.form_widgets import DatePickerWidget, YearPickerWidget
from ..utils import (
    REQUIRED,
    element,
    field_errors,
    hook,
    hooks_of,
    not_a_choice,
    render_cotton,
    split_class,
)


class LabelledForm(forms.Form):
    text = forms.CharField(label="Text")
    optional = forms.CharField(label="Optional", required=False)
    unlabelled = forms.CharField(label=False)
    remark = forms.CharField(label="Remark", widget=forms.Textarea)
    select = forms.ChoiceField(label="Select", choices=[("a", "A")])
    date = forms.DateField(label="Date", widget=DatePickerWidget())
    year = forms.IntegerField(label="Year", widget=YearPickerWidget())
    file = forms.FileField(label="File")
    done = forms.BooleanField(label="Done")
    total_sum = forms.CharField(label="Sum")


def test_a_field_draws_its_label_after_its_control():
    content = render_cotton(
        '<c-form-body :form="page_form" />', page_form=LabelledForm()
    )

    assert field_boxes(content) == [
        ("field", [("input", "id_text", " "), ("form-label", "id_text", "Text*")]),
        (
            "field",
            [("input", "id_optional", " "), ("form-label", "id_optional", "Optional")],
        ),
        ("field", [("input", "id_unlabelled", " ")]),
        (
            "field",
            [("textarea", "id_remark", " "), ("form-label", "id_remark", "Remark*")],
        ),
        (
            "field",
            [("select", "id_select", ""), ("form-label", "id_select", "Select*")],
        ),
        ("field", [("input", "id_date", " "), ("form-label", "id_date", "Date*")]),
        ("field", [("input", "id_year", " "), ("form-label", "id_year", "Year*")]),
        (
            "field",
            [
                ("input", "id_file", ""),
                ("label", "id_file", "Pasirinkti failąFailas nepasirinktas"),
                ("form-label", "id_file", "File*"),
            ],
        ),
        ("form-check", [("input", "id_done", ""), ("form-label", "id_done", "Done*")]),
        (
            "field",
            [("input", "id_total_sum", " "), ("form-label", "id_total_sum", "Sum")],
        ),
    ]


INVALID_CONTROL = re.compile(
    rf"<(?=[^>]*\s{hook('is-invalid')})" + r'\w+\b[^>]*\s(?:id|for)="([^"]*)"'
)


def test_a_refused_form_marks_its_invalid_controls_alone():
    form = LabelledForm(data={"text": "a", "date": "1999-01-01", "unlabelled": "a"})

    content = render_cotton('<c-form-body :form="page_form" />', page_form=form)

    # the file's is the label drawn for it: its own input is hidden
    marked = INVALID_CONTROL.findall(content)
    assert marked == [
        "id_remark",
        "id_select",
        "id_year",
        "id_file",
        "id_done",
        "id_total_sum",
    ]


def test_a_field_draws_its_help_text():
    class HelpedForm(forms.Form):
        title = forms.CharField(help_text="<b>Ten</b> letters")

    content = render_cotton('<c-form-body :form="page_form" />', page_form=HelpedForm())

    assert re.findall(rf"<div {hook('form-text')}>(.*?)</div>", content) == [
        "<b>Ten</b> letters"
    ]


def field_boxes(content):
    """(hook, parts) of each `<div>` that boxes a control with its label; its parts are
    in order each control (tag, id, placeholder) and each label (its hook or tag, for,
    text)."""
    return [
        (
            "".join(split_class(box[0], "field", "form-check")[0]),
            box_parts(content[box.end() : closing_div(content, box.end())]),
        )
        for box in re.finditer(r"<div\b[^>]*>", content)
        if split_class(box[0], "field", "form-check")[0]
    ]


def box_parts(inside):
    return [
        (
            "".join(split_class(attrs, "form-label")[0]) or tag,
            "".join(re.findall(r'\s(?:id|for)="([^"]*)"', attrs)),
            re.sub(r"<[^>]*>|\s{2,}", "", text)
            if tag == "label"
            else "".join(re.findall(r'\splaceholder="([^"]*)"', attrs)),
        )
        for tag, attrs, text in re.findall(
            r"<(input|select|textarea|label)\b([^>]*)>"
            r"([^<]*(?:<(?!/?(?:input|select|textarea|label)\b)[^<]*)*)",
            inside,
        )
    ]


def test_the_delete_confirmation_is_a_field_holding_its_label():
    content = render_cotton(
        "{% include 'core/generic_delete_form.html' %}",
        delete_confirm="Kava",
        delete_confirm_label="Title to type",
    )

    assert field_boxes(content) == [
        (
            "field",
            [
                ("input", "delete-confirm", " "),
                ("form-label", "delete-confirm", "Title to type"),
            ],
        )
    ]


def closing_div(content, start):
    """Where the `<div>` whose content opens at `start` closes."""
    depth = 1
    for tag in re.finditer(r"<(/?)div\b", content[start:]):
        depth += -1 if tag[1] else 1
        if not depth:
            return start + tag.start()
    raise ValueError("an unclosed <div>")


def test_the_sum_field_ends_in_its_add_button():
    content = render_cotton(
        '<c-input-sum-price :field="field" />', field=LabelledForm()["total_sum"]
    )

    row = re.search(element("div", "item-price") + "[^>]*>", content)
    inside = content[row.end() : closing_div(content, row.end())]
    buttons = re.findall(
        r'<button type="button" id="([^"]*)"([^>]*)>\s*([^<]*?)\s*</button>', content
    )
    assert (
        re.findall(r'<(?:input|button)\b[^>]*\sid="([^"]*)"', inside),
        [
            (name, split_class(attrs, "button-secondary", "glyph-plus")[0], text)
            for name, attrs, text in buttons
        ],
    ) == (
        ["id_total_sum", "add_price"],
        [("add_price", ("button-secondary", "glyph-plus"), "Pridėti")],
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
            ' data-empty="Failas nepasirinktas" :data-chosen="name !== \'\'"'
            ' x-text="name || $el.dataset.empty"',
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
    assert actual == ([("Dabar", "/media/1/bill.pdf", "bill.pdf")], clear)


@pytest.mark.parametrize(
    "initial, required",
    [
        pytest.param({}, [True], id="no_file"),
        pytest.param({"file": SavedFile()}, [False], id="a_held_file"),
    ],
)
def test_a_required_file_is_asked_for_until_one_is_held(initial, required):
    form = PageForm(initial=initial)

    content = render_cotton('<c-input-file :field="field" />', field=form["file"])

    boxes = re.findall(r'<input type="file"[^>]*>', content)
    assert [" required" in box for box in boxes] == required


# expense_form.js clears the server's error as the element after the row
def test_a_sums_error_follows_its_row():
    form = LabelledForm(data={})

    content = render_cotton(
        '<c-input-sum-price :field="field" />', field=form["total_sum"]
    )

    row = re.search(element("div", "item-price") + "[^>]*>", content)
    after = content[closing_div(content, row.end()) :]
    assert re.findall(
        rf"\A</div>\s*<div {hook('invalid-feedback')}>([^<]*)</div>", after
    ) == [REQUIRED]


def test_a_current_file_stands_above_its_fields_box():
    form = LabelledForm(initial={"file": SavedFile()})

    content = render_cotton('<c-input-file :field="field" />', field=form["file"])

    meant = ("input-group", "field", "file-input")
    boxes = [
        split_class(tag, *meant)[0] for tag in re.findall(r"<div\b[^>]*>", content)
    ]
    assert [box for box in boxes if box] == [
        ("input-group",),
        ("field",),
        ("file-input",),
    ]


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


AUTOFOCUSED = re.compile(r'<input\b[^>]*\sid="([^"]*)"[^>]*\sautofocus\b')


@pytest.mark.parametrize(
    "attrs, focused",
    [
        pytest.param({"autofocus": True}, ["id_picks_0"], id="autofocus"),
        pytest.param({}, [], id="none"),
    ],
)
def test_a_checkbox_lists_autofocus_is_its_first_boxs(attrs, focused):
    form = PicksForm()
    form.fields["picks"].widget.attrs.update(attrs)

    content = render_cotton('<c-form-body :form="page_form" />', page_form=form)

    assert AUTOFOCUSED.findall(content) == focused


@pytest.mark.parametrize(
    "component, field, drawn",
    [
        pytest.param(
            '<c-input-checkbox-list :field="field" />',
            "picks",
            [("id_picks_error", [not_a_choice(8)])],
            id="checkbox_list",
        ),
        pytest.param(
            '<c-input-text :field="field" errors_id="named" />',
            "title",
            [("named", [REQUIRED])],
            id="text_given_an_id",
        ),
        pytest.param('<c-input-text :field="field" />', "title", [], id="text"),
    ],
)
def test_an_errors_id_holds_the_fields_messages(component, field, drawn):
    class TitledForm(PicksForm):
        title = forms.CharField()

    form = TitledForm(data={"picks": ["8"], "title": ""})

    content = render_cotton(component, field=form[field])

    boxes = re.findall(
        rf'<div id="([^"]*)">((?:<div {hook("invalid-feedback")}>[^<]*</div>)+)</div>',
        content,
    )
    assert [(id_, re.findall(r">([^<]+)<", errors)) for id_, errors in boxes] == drawn


def test_a_list_with_no_error_draws_no_errors_id():
    content = render_cotton(
        '<c-input-checkbox-list :field="field" />', field=PicksForm()["picks"]
    )

    assert "id_picks_error" not in content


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
