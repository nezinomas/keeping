function withPoints(text) {
    return text.replace(/,/g, ".").replace(/[\s€]/g, "");
}


// The figure a typed sum comes to, 0 for an empty box; NaN when it cannot be read.
function readSum(text) {
    if (!text.trim()) {
        return 0;
    }

    // a letter or another sign dropped would leave another sum: 3x2,50 is no 32,50
    if (/[^\d\s.,+\-*\/€]/.test(text)) {
        return NaN;
    }

    // eval reads a figure's leading nought as octal: 010 is 8, 05.50 an error
    const sum = withPoints(text).replace(/(?<![\d.])0+(?=\d)/g, "");
    // to eval a comment starts here, and the rest would go unsaid
    if (/\/[/*]/.test(sum)) {
        return NaN;
    }
    try {
        const figure = eval(sum);
        return Number.isFinite(figure) ? figure : NaN;
    } catch (e) {
        return NaN;
    }
}


// Whether a figure added as it stands has a third decimal: 1.500 may be a thousand and
// a half. One multiplied or divided may have it, as a weight does: 0,345*12,99.
function hasThirdDecimal(text) {
    return /(?<![\d.*\/]|[*\/][+-])\d*\.\d{3,}(?![\d*\/])/.test(withPoints(text));
}


// The server's own words for what is wrong with the box, "" for nothing.
function sumError(box, sum) {
    const { invalid, decimals } = box.closest(".item-price").dataset;
    if (Number.isNaN(sum)) {
        return invalid;
    }

    return hasThirdDecimal(box.value) ? decimals : "";
}


function showSumError(box, message) {
    const row = box.closest(".item-price");

    box.classList.toggle("is-invalid", Boolean(message));
    box.removeAttribute("aria-invalid");
    if (row.nextElementSibling?.matches(".invalid-feedback")) {
        row.nextElementSibling.remove();
    }
    if (message) {
        box.setAttribute("aria-invalid", "true");
        const error = document.createElement("div");
        error.className = "invalid-feedback";
        error.textContent = message;
        row.after(error);
    }
}


// The server's refusal of the full price, drawn beside its field.
function clearTotalError(totalField) {
    totalField.classList.remove("is-invalid");
    totalField.removeAttribute("aria-invalid");
    totalField.closest(".field").parentElement
        .querySelectorAll(":scope > .invalid-feedback")
        .forEach((error) => error.remove());
}


/* sum prices */
function sumPrices() {
    let totalField = document.getElementById("id_price");
    let priceField = document.getElementById("id_total_sum");

    // a stored save's answer sets the total back, and a sum added meanwhile with it
    if (priceField.form.classList.contains("htmx-request")) {
        priceField.dataset.pressedAt = performance.now();
        return;
    }

    let totalValue = parseFloat(totalField.value) || 0;
    let priceValue = readSum(priceField.value);

    const error = sumError(priceField, priceValue);
    showSumError(priceField, error);
    if (error) {
        return;
    }

    let finalPrice = totalValue + priceValue;
    if (!finalPrice || finalPrice <= 0) {
        finalPrice = 0;
    }

    totalField.value = finalPrice.toFixed(2);
    // read as written: 0.001 is still 0.00
    if (priceField.value.trim() && Number(totalField.value) > 0) {
        clearTotalError(totalField);
    }
    priceField.value = "";
};


// A text typed, or pressed to be added, since the save left waits for the next expense.
function resetSumBox({ request, sentAt }) {
    const box = document.getElementById("id_total_sum");
    if (!box) {
        return;
    }

    showSumError(box, "");
    const isPressedSince = Number(box.dataset.pressedAt) > sentAt;
    if (box.value === request.body.get("total_sum") && !isPressedSince) {
        box.value = "";
    }
}


/**
 * Resets form fields after submission if triggered by the "_new" button.
 */
function resetFormFields(event) {
    // modal.js's reading, one for both
    const { targetId, text, failed, left, submitterId } = readSwap(event);

    // Exit unless mainModal's own open form was stored
    if (targetId !== "mainModal" || text || failed || left) {
        return;
    }

    // Exit unless the form stays open for another row
    if (submitterId !== "_new") {
        return;
    }

    // Exit if the active form is not an expense form
    const isExpenseForm = document.getElementById("id_total_sum") || document.getElementById("id_expense_type");
    if (!isExpenseForm) {
        return;
    }

    // Define default field values
    const defaultValues = {
        quantity: "1",
        price: "0.00"
    };

    // Reset form fields
    for (const [key, value] of Object.entries(defaultValues)) {
        const field = document.getElementById(`id_${key}`);
        field && (field.value = value);
    }

    resetSumBox(event.detail.ctx);

    // Reset exception checkbox
    const exceptionCheckbox = document.getElementById("id_exception");
    exceptionCheckbox && (exceptionCheckbox.checked = false);
}


// the form may be shut before this script arrives
document.getElementById("add_price")?.addEventListener("click", sumPrices);


/*
Enter on id_total_sum input calls sumPrices()
Enter on the rest of form inputs saves the form
*/
document.querySelector(".modal-form")?.addEventListener("keypress", (e) => {
    if (e.key === "Enter" && e.target.id === "id_total_sum") {
        e.preventDefault();
        sumPrices();
    }
});


htmx.on("htmx:before:swap", resetFormFields);