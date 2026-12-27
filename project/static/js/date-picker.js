function initializeLitepicker(input) {
    return new Litepicker({
        element: input,
        // a dialog hides what sits on <body>; its field's box, not the dialog, as
        // Litepicker places itself from its parent's bottom edge
        parentEl: input.closest('dialog .field'),
        format: 'YYYY-MM-DD',
        lang: datePickerTrans.lang,
        tooltipText: datePickerTrans.tooltipText,
    });
}


// a form opened over a page with a field of its own runs this again: that field keeps
// the earlier run's picker until destroyed
(window.datePickers ?? []).forEach((picker) => picker.destroy());
window.datePickers = [...document.querySelectorAll('.date-picker')].map(initializeLitepicker);
