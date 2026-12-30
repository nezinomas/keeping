// htmx gives focus back only by id, and a step to the year's edge redraws the row
// without the pressed step's: the step left in the row takes the focus
var monthStepPressed = false;
// a second press ends the first one's request: only the last one's end counts
var lastRequest = {};

document.addEventListener("htmx:before:request", (event) => {
    lastRequest = event.detail.ctx;
    monthStepPressed = event.target === document.activeElement
        && event.target.classList.contains("month-step");
});

document.addEventListener("htmx:finally:request", (event) => {
    if (!monthStepPressed || event.detail.ctx !== lastRequest) {
        return;
    }
    monthStepPressed = false;
    if (document.activeElement === document.body) {
        document.querySelector(".month-step").focus();
    }
});
