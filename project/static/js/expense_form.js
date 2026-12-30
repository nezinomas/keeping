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
    const sum = text
        .replace(/,/g, ".")
        .replace(/[\s€]/g, "")
        .replace(/(?<![\d.])0+(?=\d)/g, "");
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


// The server's own error for the box, or none.
function showSumError(box, unread) {
    const row = box.closest(".item-price");

    box.classList.toggle("is-invalid", unread);
    box.removeAttribute("aria-invalid");
    if (row.nextElementSibling?.matches(".invalid-feedback")) {
        row.nextElementSibling.remove();
    }
    if (unread) {
        box.setAttribute("aria-invalid", "true");
        const error = document.createElement("div");
        error.className = "invalid-feedback";
        error.textContent = row.dataset.invalid;
        row.after(error);
    }
}


/* sum prices */
function sumPrices() {
    let totalField = document.getElementById("id_price");
    let priceField = document.getElementById("id_total_sum");

    let totalValue = parseFloat(totalField.value) || 0;
    let priceValue = readSum(priceField.value);

    showSumError(priceField, Number.isNaN(priceValue));
    if (Number.isNaN(priceValue)) {
        return;
    }

    let finalPrice = totalValue + priceValue;
    if (!finalPrice || finalPrice <= 0) {
        finalPrice = 0;
    }

    totalField.value = finalPrice.toFixed(2);
    priceField.value = "";
};


// A text typed since the save left is the next expense's, and stays.
function resetSumBox(posted) {
    const box = document.getElementById("id_total_sum");
    if (!box) {
        return;
    }

    showSumError(box, false);
    if (box.value === posted) {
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
        price: "0.0"
    };

    // Reset form fields
    for (const [key, value] of Object.entries(defaultValues)) {
        const field = document.getElementById(`id_${key}`);
        field && (field.value = value);
    }

    resetSumBox(event.detail.ctx.request.body.get("total_sum"));

    // Reset exception checkbox
    const exceptionCheckbox = document.getElementById("id_exception");
    exceptionCheckbox && (exceptionCheckbox.checked = false);
}


document.getElementById("add_price").addEventListener("click", sumPrices);


/*
Enter on id_total_sum input calls sumPrices()
Enter on the rest of form inputs saves the form
*/
document.querySelector(".modal-form").addEventListener("keypress", (e) => {
    if (e.key === "Enter" && e.target.id === "id_total_sum") {
        e.preventDefault();
        sumPrices();
    }
});


htmx.on("htmx:before:swap", resetFormFields);