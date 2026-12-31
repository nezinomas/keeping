const FORM_FIELDS = ['price', 'fee', 'quantity', 'stdav', 'title', 'remark', 'attachment'];


class Modal {
    constructor(id) {
        this.id = id;
    }

    get container() {
        return document.querySelector(`#${this.id}Container`);
    }

    get form() {
        return this.container.querySelector('.modal-form');
    }

    get isOpen() {
        return this.container.open;
    }

    show() {
        // a refused save is drawn into the open dialog, its field keeping the focus
        if (this.isOpen) {
            this.#showFirstError();
            return;
        }

        // a menu gives the focus back to its button, which takes it again as the dialog
        // closes; the act pressed would be hidden by then
        document.activeElement?.closest('[popover]')?.hidePopover();
        this.container.showModal();
        this.#focusForm();
        // the browser scrolls it back to where the last form was left
        this.container.scrollTop = 0;
        // a refusal answered after its form was closed
        this.#showFirstError();
    }

    // a field with its message, or a line about the whole form
    #showFirstError() {
        this.form?.querySelector('div:has(> .invalid-feedback), .alert-danger:not([hidden])')
            ?.scrollIntoView({ block: 'nearest' });
    }

    // Firefox focuses the header's button, where Enter would close the form
    #focusForm() {
        const form = this.form;
        (form?.querySelector('[autofocus]:enabled') ?? form)?.focus();
    }

    close() {
        this.container.close();
    }

    // after every way out, Escape's too, which the browser closes by itself
    dropForm() {
        const form = this.form;
        if (!form || this.isOpen) {
            return;
        }

        // a phone's page scrolls again only once its date picker hides
        (window.datePickers ?? []).forEach((picker) => picker.hide());
        // on #mainModal, as a refused save's answer brings a new form
        const state = Alpine.$data(form);
        if (state.unsure) {
            readTheListsAnew();
        } else if (state.inserted) {
            reloadTheTab(form);
        }

        state.unsure = false;
        state.inserted = false;
        form.remove();
    }

    resetForm() {
        const form = this.form;
        if (!form) {
            return;
        }

        this.#fieldSelectors(form).forEach(
            (selector) => this.#resetField(form, selector)
        );
    }

    resetErrorMessages() {
        const form = this.form;
        if (!form) {
            return;
        }

        form.querySelectorAll('.invalid-feedback').forEach((el) => el.remove());
        form.querySelectorAll('.is-invalid').forEach(
            (el) => el.classList.remove('is-invalid')
        );
    }

    // beside an earlier save's that may be stored, which a form drawn anew keeps too
    showFailure(failure) {
        const line = this.form?.querySelector('.modal-stale');
        if (!line) {
            return;
        }

        const { unsure } = Alpine.$data(this.form);
        const failures = new Set([unsure && 'unsure', failure].filter(Boolean));
        line.hidden = !failures.size;
        if (failures.size) {
            line.querySelector('strong').textContent = failureWords(failures);
            // a long form may be scrolled past it
            line.scrollIntoView({ block: 'nearest' });
        }
    }

    #fieldSelectors(form) {
        const totalForms = form.querySelector('#id_form-TOTAL_FORMS');
        if (!totalForms) {
            return FORM_FIELDS.map((field) => `#id_${field}`);
        }

        const rows = Array.from({ length: Number(totalForms.value) }, (_, i) => i);
        return FORM_FIELDS.flatMap(
            (field) => rows.map((i) => `#id_form-${i}-${field}`)
        );
    }

    #resetField(form, selector) {
        const input = form.querySelector(selector);
        if (input) {
            input.value = '';
        }
    }
}


const MODALS = {
    mainModal: new Modal('mainModal'),
    imgModal: new Modal('imgModal'),
};


function modalIn(container) {
    return Object.values(MODALS).find((modal) => modal.container === container);
}


// how a save failed, a key of the page's line; '' for one that did not
function failureOf({ response, text }) {
    // no answer, or one cut off, or a server's error: the row may be stored all the same
    if (text === undefined || response.status >= 500) {
        return 'unsure';
    }

    if (response.status === 403) {
        return 'stale';
    }

    return response.status >= 400 ? 'refused' : '';
}


function pageLine() {
    return document.querySelector('.page-stale');
}


// side by side: none hides another
function failureWords(failures) {
    return [...failures].map((failure) => pageLine().dataset[failure]).join(' · ');
}


const pageFailures = new Set();
let lastFailedSave = 0;


function drawThePageLine() {
    const line = pageLine();
    line.hidden = !pageFailures.size;
    if (pageFailures.size) {
        line.textContent = failureWords(pageFailures);
    }
}


// a row that may be stored stays named, whatever a later save's failure
function tellOnThePage(ctx) {
    lastFailedSave = Math.max(lastFailedSave, ctx.sentAt);
    pageFailures.delete('stale');
    pageFailures.delete('refused');
    pageFailures.add(failureOf(ctx));
    drawThePageLine();
}


// a Modal's form or the quick-add sheet: another button's empty answer stores no row. A
// form refused is drawn anew; a sent invitation's answer is marked done
function isStored(ctx) {
    const { text, sourceElement } = ctx;
    return !failureOf(ctx)
        && sourceElement.matches('.modal-form, #quick-add form')
        && (!text || text.includes(' data-done'));
}


// a token taken ends the stale line, a save stored every save's
function dropASavesLine(ctx) {
    // a slow answer to a save sent before the failed one tells nothing of it
    if (ctx.sentAt < lastFailedSave) {
        return;
    }

    pageFailures.delete('stale');
    if (isStored(ctx)) {
        pageFailures.delete('unsure');
        pageFailures.delete('refused');
    }

    drawThePageLine();
}


// the lists that may hold a row whose save got no clear answer
function readTheListsAnew() {
    if (!navigator.onLine) {
        window.addEventListener('online', readTheListsAnew, { once: true });
        return;
    }

    htmx.trigger(document.body, 'reload');
    // the main menu's Counters
    htmx.trigger(document.body, 'unsureSave');
}


function reloadTheTab({ dataset: { hxTriggerForm } }) {
    if (hxTriggerForm) {
        htmx.trigger('body', hxTriggerForm, {});
    }
}


// once its dialog closes; a form left before its answer was closed too early for that
function reloadAfterAnInsert(form) {
    if (!('hxInserts' in form.dataset)) {
        return;
    }

    if (form.isConnected) {
        Alpine.$data(form).inserted = true;
        return;
    }

    reloadTheTab(form);
}


function readSwap(e) {
    const ctx = e.detail.ctx;
    return {
        // the server refused it: noSwap draws nothing, yet the swap's events fire
        failed: ctx?.response?.status >= 400,
        // its form was closed before the answer: an open dialog is another's
        left: !ctx?.sourceElement?.isConnected,
        targetId: ctx?.target?.id,
        text: ctx?.text,
        submitterId: ctx?.request?.submitter?.id,
    };
}


function opensModal(ctx) {
    return ctx.request.method === 'GET' && ctx.target.id in MODALS;
}


function drawsDone(tasks) {
    return tasks.some(({ fragment }) => fragment.querySelector('[data-done]'));
}


function closeOnAWayOut() {
    // the backdrop's press lands on the container itself, as wide as the screen; so does
    // the click of a drag out of a field or into one, though one end lies in the form
    let isBeside = false;
    document.addEventListener('mousedown', ({ target }) => {
        isBeside = target.matches('.modal');
    });
    document.addEventListener('mouseup', ({ target }) => {
        isBeside &&= target.matches('.modal');
    });
    document.addEventListener('click', ({ target }) => {
        if (target.matches('.modal-close') || (isBeside && target.matches('.modal'))) {
            modalIn(target.closest('.modal')).close();
        }
    });


    // captured, as `close` does not bubble; the launcher's close is no modal's
    document.addEventListener(
        'close', (event) => modalIn(event.target)?.dropForm(), { capture: true }
    );
}


// a dialog drawn while its opener is still pressed, by a double click or a held key: the
// rest would press what came in its place, the backdrop or a button of the form
function endAnAnsweredPress() {
    let isAnswered = false;
    htmx.on('htmx:after:swap', (e) => {
        isAnswered ||= opensModal(e.detail.ctx) && !readSwap(e).failed;
    });


    // the rest would send a failed save again, unread, and may store its row twice
    function endAFailedSaves(ctx) {
        isAnswered ||= ctx.request.method !== 'GET';
    }


    onNoAnswer(endAFailedSaves);
    htmx.on('htmx:response:error', ({ detail: { ctx } }) => endAFailedSaves(ctx));


    function endTheRest(type, isNewPress) {
        document.addEventListener(type, (event) => {
            if (isNewPress(event)) {
                isAnswered = false;
                return;
            }

            if (isAnswered) {
                event.preventDefault();
                event.stopPropagation();
            }
        }, { capture: true });
    }


    // the mouse's press too: it would take the focus out of the form
    endTheRest('mousedown', ({ detail }) => detail < 2);
    endTheRest('click', ({ detail }) => detail < 2);
    endTheRest('keydown', ({ repeat }) => !repeat);
}


function drawTheLastPress() {
    // the last press picks the dialog, however late an earlier one is answered; kept by
    // its element, as a double click's second request may be dropped
    let lastOpener;
    htmx.on('htmx:config:request', ({ detail: { ctx } }) => {
        if (opensModal(ctx)) {
            lastOpener = ctx.sourceElement;
        }
    });


    htmx.on('htmx:before:swap', (e) => {
        const { ctx } = e.detail;
        if (opensModal(ctx) && ctx.sourceElement !== lastOpener) {
            e.preventDefault();
        }
    });


    // an answer marked data-done never replaces a dialog opened since; a refused save's
    // errors do
    htmx.on('htmx:before:swap', (e) => {
        const { left } = readSwap(e);
        if (left && MODALS.mainModal.isOpen && drawsDone(e.detail.tasks)) {
            e.preventDefault();
        }
    });


    htmx.on('htmx:after:swap', (e) => {
        const { targetId, text, failed } = readSwap(e);
        // htmx 4 fires this event for an empty answer too, a save's: a dialog that
        // `_close` closed in before:swap would reopen empty
        if (!text || failed) {
            return;
        }

        if (targetId === MODALS.mainModal.id) {
            MODALS.mainModal.showFailure('');
        }

        MODALS[targetId]?.show();
        if (opensModal(e.detail.ctx)) {
            pageFailures.delete('unopened');
            drawThePageLine();
        }
    });


    function tellOfAFailedOpening(ctx) {
        if (opensModal(ctx) && ctx.sourceElement === lastOpener) {
            pageFailures.add('unopened');
            drawThePageLine();
        }
    }


    onNoAnswer(tellOfAFailedOpening);
    htmx.on('htmx:response:error', ({ detail: { ctx } }) => tellOfAFailedOpening(ctx));


    htmx.on('htmx:after:swap', (e) => {
        const { targetId, failed } = readSwap(e);
        if (targetId !== MODALS.imgModal.id || failed) {
            return;
        }

        // the opener's own url, though a Tab drawn anew has taken it off the page: htmx
        // names the target in its place by now
        MODALS.imgModal.container.querySelector('img').src = lastOpener.dataset.url;
    });
}


// htmx's error is also a script's, or a swap's of an answer that came whole
function onNoAnswer(tell) {
    htmx.on('htmx:error', ({ detail: { ctx } }) => {
        if (ctx && ctx.text === undefined) {
            tell(ctx);
        }
    });
}


function followASave() {
    document.addEventListener('submit', (event) => {
        if (event.target.matches('.modal-form')) {
            event.preventDefault();
        }
    });


    function tellOfAModalSave(ctx) {
        const { mainModal } = MODALS;
        const failure = failureOf(ctx);
        const isOpen = ctx.sourceElement === mainModal.form;
        if (isOpen) {
            const state = Alpine.$data(ctx.sourceElement);
            // a stored save's own answer reloads the list
            state.unsure = failure === 'unsure' || (state.unsure && !isStored(ctx));
            mainModal.showFailure(failure);
        }

        if (!failure) {
            dropASavesLine(ctx);
        } else if (!isOpen) {
            // the open form's own line names its failure
            tellOnThePage(ctx);
        }

        if (failure === 'unsure' && !isOpen) {
            readTheListsAnew();
        }
    }


    htmx.on('htmx:before:request', ({ detail: { ctx } }) => {
        ctx.sentAt = performance.now();
    });


    // each answer to a save, so a line shown goes once a later save is taken
    htmx.on('htmx:after:request', ({ detail: { ctx } }) => {
        // a load carries no token
        if (ctx.request.method === 'GET') {
            return;
        }

        if (ctx.sourceElement.matches('.modal-form')) {
            tellOfAModalSave(ctx);
            return;
        }

        if (failureOf(ctx) === 'stale') {
            tellOnThePage(ctx);
            return;
        }

        dropASavesLine(ctx);
    });


    onNoAnswer((ctx) => {
        if (ctx.sourceElement.matches('.modal-form')) {
            tellOfAModalSave(ctx);
        }
    });


    htmx.on('htmx:before:swap', (e) => {
        const { targetId, text, failed, left, submitterId } = readSwap(e);
        if (targetId !== MODALS.mainModal.id || text || failed) {
            return;
        }

        const form = e.detail.ctx.sourceElement;
        reloadAfterAnInsert(form);
        if (left) {
            return;
        }

        MODALS.mainModal.resetErrorMessages();
        MODALS.mainModal.resetForm();

        if (submitterId === '_close') {
            MODALS.mainModal.close();
        }
    });
}


// Enter in the expense form's price box adds it, once expense_form.js has come with the
// form; until then it would save the full price without it
function keepEnterFromSavingThePrice() {
    document.addEventListener('keypress', (event) => {
        if (event.key === 'Enter' && event.target.matches('#id_total_sum')) {
            event.preventDefault();
        }
    });
}


function initializeModals() {
    closeOnAWayOut();
    endAnAnsweredPress();
    drawTheLastPress();
    followASave();
    keepEnterFromSavingThePrice();
}

document.addEventListener('DOMContentLoaded', initializeModals);
