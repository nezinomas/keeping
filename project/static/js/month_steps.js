// htmx gives focus back only by id, and a step to the year's edge redraws the row
// without the pressed step's: the step left in the row takes the focus
var monthStepPressed = false;

document.addEventListener("htmx:before:request", (event) => {
    monthStepPressed = event.target === document.activeElement
        && event.target.classList.contains("month-step");
});

document.addEventListener("htmx:finally:request", () => {
    if (!monthStepPressed) {
        return;
    }
    monthStepPressed = false;
    if (document.activeElement === document.body) {
        document.querySelector(".month-step").focus();
    }
});
