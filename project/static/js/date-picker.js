// the text when it is a whole date Litepicker can pick from, else empty: a day pressed
// before 1970-01-13 it writes as another, and a year of five digits it cuts to four
function drawnDate(text) {
    const date = Object.assign(document.createElement('input'), { type: 'date', value: text }).value;
    return date.length === 10 && date >= '1971' ? date : '';
}


// Litepicker draws anew the day or the step that holds the focus
function keepFocusOnEnter(event, picker, input) {
    if (event.key !== 'Enter') {
        return;
    }

    event.preventDefault();
    const { className } = event.target;
    event.target.click();
    const redrawn = picker.picker.getElementsByClassName(className)[0];
    (picker.isShowning() ? redrawn : input).focus();
}


function onFieldKey(event, picker, input) {
    if (event.key === 'Enter' && event.repeat) {
        // the Enter that picked a day, still held, would save the form
        event.preventDefault();
    }
    if (event.key !== 'ArrowDown') {
        return;
    }

    event.preventDefault();
    // Litepicker opens on a click, which also closes another field's picker
    input.click();
    if (!picker.getDate()) {
        picker.gotoDate(new Date());
    }
    const day = picker.picker.querySelector('.is-start-date') ?? picker.picker.querySelector('.is-today');
    day.focus();
}


function closeOnEscape(event) {
    const picker = window.datePickers.find((each) => each.isShowning());
    if (event.key !== 'Escape' || !(picker || event.repeat)) {
        return;
    }

    // the same Escape, still held too, would close the dialog around it
    event.preventDefault();
    // <body>: a month stepped by a press redrew the step that had the focus
    const focused = document.activeElement;
    if (picker && (focused === document.body || picker.picker.contains(focused))) {
        picker.options.element.focus();
    }
    picker?.hide();
}


function initializeLitepicker(input) {
    const typed = input.value;
    const picker = new Litepicker({
        element: input,
        // a dialog hides what sits on <body>; its field's box, not the dialog, as
        // Litepicker places itself from its parent's bottom edge
        parentEl: input.closest('dialog .field'),
        format: 'YYYY-MM-DD',
        lang: datePickerTrans.lang,
        buttonText: datePickerTrans.buttonText,
        showTooltip: false,
        onSelect: (day) => { input.value = day.format(picker.options.format); },
    });
    // made or hidden, it writes its own date over the text: 1999-02-31 read 1999-03-03
    picker.updateInput = () => {};
    input.value = typed;
    const follow = () => picker.setOptions({ startDate: drawnDate(input.value) });
    follow();
    // one handler a field: a later run's replaces that of the picker it destroyed
    input.oninput = follow;
    input.onkeydown = (event) => onFieldKey(event, picker, input);
    picker.picker.addEventListener('keydown', (event) => keepFocusOnEnter(event, picker, input));
    return picker;
}


// a form opened over a page with a field of its own runs this again: that field keeps
// the earlier run's picker until destroyed; hidden first, as an open one stops a phone's
// page from scrolling
(window.datePickers ?? []).forEach((picker) => {
    picker.hide();
    picker.destroy();
});
window.datePickers = [...document.querySelectorAll('.date-picker')].map(initializeLitepicker);
document.onkeydown = closeOnEscape;
