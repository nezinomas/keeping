const FORM_FIELDS = ['price', 'fee', 'quantity', 'title', 'remark', 'attachment'];


class Modal {
    constructor(id) {
        this.id = id;
    }

    // read on each call: imgModal's container arrives with Expenses' Duomenys tab
    // or Month's Dienos tab
    get container() {
        return document.querySelector(`#${this.id}Container`);
    }

    get form() {
        return this.container?.querySelector('.modal-form');
    }

    get isOpen() {
        return this.container?.open === true;
    }

    show() {
        // a refused save is drawn into the open dialog, its field keeping the focus
        if (this.isOpen) {
            return;
        }

        // a menu gives the focus back to its button, which takes it again as the dialog
        // closes; the act pressed would be hidden by then
        document.activeElement?.closest('[popover]')?.hidePopover();
        this.container.showModal();
        this.#focusForm();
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
        reloadAfterAnInsert(form);
        // the next form opened starts with nothing inserted; this one, untied first,
        // keeps its mark for a save answered late
        const state = Alpine.$data(form);
        Alpine.destroyTree(form);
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

    // whether the form's token is no longer the session's
    markStale(isStale) {
        const line = this.form.querySelector('.modal-stale');
        line.hidden = !isStale;
        if (isStale) {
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


function reloadAfterAnInsert(form) {
    const { hxTriggerForm, hxInserted } = form.dataset;
    if (hxTriggerForm && hxInserted) {
        htmx.trigger('body', hxTriggerForm, {});
    }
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
        url: ctx?.sourceElement?.dataset?.url,
        submitterId: ctx?.request?.submitter?.id,
    };
}


function opensModal(ctx) {
    return ctx.request.method === 'GET' && ctx.target.id in MODALS;
}


function drawsDone(tasks) {
    return tasks.some(({ fragment }) => fragment.querySelector('[data-done]'));
}


function showImage(e) {
    const modal = MODALS.imgModal;
    const { targetId, url } = readSwap(e);
    if (targetId !== modal.id || !url) {
        return;
    }

    const image = document.createElement('img');
    image.src = url;
    modal.container?.querySelector('.modal-body')?.replaceChildren(image);
}


function closeOnAWayOut() {
    // a backdrop click lands on the container itself, as wide as the screen
    document.addEventListener('click', (event) => {
        if (event.target.matches('.modal, .modal-close')) {
            modalIn(event.target.closest('.modal')).close();
        }
    });


    // captured: `close` does not bubble, and imgModal's container arrives with a Tab;
    // the launcher's close is no modal's
    document.addEventListener(
        'close', (event) => modalIn(event.target)?.dropForm(), { capture: true }
    );
}


function drawTheLastPress() {
    // the last press picks the dialog, however late an earlier one is answered; kept by
    // its element and url, as a double click's second request may be dropped
    let lastOpener;
    let lastAsked;
    htmx.on('htmx:config:request', ({ detail: { ctx } }) => {
        if (opensModal(ctx)) {
            lastOpener = ctx.sourceElement;
            ctx.asked = ctx.request.action;
            lastAsked = ctx.asked;
        }
    });


    htmx.on('htmx:before:swap', (e) => {
        const { ctx } = e.detail;
        const isLast = ctx.sourceElement === lastOpener && ctx.asked === lastAsked;
        // imgModal goes with its Tab, and the Tab drawn since holds an empty one
        if (opensModal(ctx) && !(isLast && ctx.target.isConnected)) {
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

        MODALS[targetId]?.show();
    });


    htmx.on('htmx:after:swap', showImage);
}


function followASave() {
    document.addEventListener('submit', (event) => {
        if (event.target.matches('.modal-form')) {
            event.preventDefault();
        }
    });


    // each answer to a save, so a line shown goes once a later save's token is taken
    htmx.on('htmx:after:request', ({ detail: { ctx } }) => {
        const { mainModal } = MODALS;
        if (ctx.sourceElement === mainModal.form) {
            mainModal.markStale(ctx.response.status === 403);
        }
    });


    htmx.on('htmx:before:swap', (e) => {
        const { targetId, text, failed, left, submitterId } = readSwap(e);
        if (targetId !== MODALS.mainModal.id || text || failed) {
            return;
        }

        if (left) {
            // the reload at its closing may have come before the row was stored
            reloadAfterAnInsert(e.detail.ctx.sourceElement);
            return;
        }

        MODALS.mainModal.resetErrorMessages();
        MODALS.mainModal.resetForm();

        if (submitterId === '_close') {
            MODALS.mainModal.close();
        }
    });
}


function initializeModals() {
    closeOnAWayOut();
    drawTheLastPress();
    followASave();
}

document.addEventListener('DOMContentLoaded', initializeModals);
