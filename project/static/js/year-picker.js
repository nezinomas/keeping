function initializeYearPicker(input) {
    const { clear, clearSelection, previous, next, year } = input.dataset;
    window.initYearPickerForModal(input.id, {
        // a dialog hides what sits on <body>, the picker's place with no container;
        // in its field's box, Tab goes from the field to the picker
        container: input.closest('dialog .field'),
        labels: { clear, clearSelection, previous, next, year },
    });
}


// a locked field takes no click, yet a finger's `touchstart` reaches the picker
document.querySelectorAll('.year-picker:enabled').forEach(initializeYearPicker);
