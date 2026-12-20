/* The Picker's search (Q22): case and accents folded, so "zaislai" finds "Žaislai". */
function foldTitle(text) {
    return text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLocaleLowerCase("lt");
}

/* Whether a `[data-title]` inside any of `rows` holds `query`. */
function pickerFinds(query, ...rows) {
    const folded = foldTitle(query);
    return rows.some(row => [...row.querySelectorAll("[data-title]")]
        .some(title => foldTitle(title.dataset.title).includes(folded)));
}
