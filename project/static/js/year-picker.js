function initializeYearPicker(input) {
    const { clear, clearSelection, previous, next, year } = input.dataset;
    window.initYearPickerForModal(input.id, {
        // a dialog hides what sits on <body>, the picker's place with no container
        container: input.closest('dialog'),
        labels: { clear, clearSelection, previous, next, year },
    });
}


document.querySelectorAll('.year-picker').forEach(initializeYearPicker);
