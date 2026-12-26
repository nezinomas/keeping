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
        return this.container?.hidden === false;
    }

    show() {
        const container = this.container;
        if (!container) {
            return;
        }

        container.hidden = false;

        // a pressed menu act keeps focus, and :focus-within would hold its menu open
        if (document.activeElement?.closest('.dropdown__menu')) {
            document.activeElement.blur();
        }
    }

    hide() {
        const container = this.container;
        if (!container) {
            return;
        }

        container.hidden = true;

        const form = this.form;
        if (form) {
            reloadAfterAnInsert(form);
            // the next form opened starts with nothing inserted; this one, untied first,
            // keeps its mark for a save answered late
            const state = Alpine.$data(form);
            Alpine.destroyTree(form);
            state.inserted = false;
            form.remove();
        }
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


function hideModalIn(container) {
    Object.values(MODALS).find((modal) => modal.container === container)?.hide();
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


function opensMainModal(ctx) {
    return ctx.request.method === 'GET' && ctx.target.id === MODALS.mainModal.id;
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


function initializeModals() {
    document.addEventListener('submit', (event) => {
        if (event.target.matches('.modal-form')) {
            event.preventDefault();
        }
    });


    // a backdrop click lands on the container itself, outside its dialog
    document.addEventListener('click', (event) => {
        if (event.target.matches('.modal, .modal-close')) {
            hideModalIn(event.target.closest('.modal'));
        }
    });


    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            Object.values(MODALS).filter((modal) => modal.isOpen).forEach(
                (modal) => modal.hide()
            );
        }
    });


    // the last press picks the dialog, however late an earlier one is answered; kept by
    // its element and url, as a double click's second request may be dropped
    let lastOpener;
    let lastAsked;
    htmx.on('htmx:config:request', ({ detail: { ctx } }) => {
        if (opensMainModal(ctx)) {
            lastOpener = ctx.sourceElement;
            ctx.asked = ctx.request.action;
            lastAsked = ctx.asked;
        }
    });


    htmx.on('htmx:before:swap', (e) => {
        const { ctx } = e.detail;
        const isLast = ctx.sourceElement === lastOpener && ctx.asked === lastAsked;
        if (opensMainModal(ctx) && !isLast) {
            e.preventDefault();
        }
    });


    // an answer marked data-done never replaces a dialog opened since; any other text,
    // a refused save's errors or the login page, does
    htmx.on('htmx:before:swap', (e) => {
        const { left } = readSwap(e);
        if (left && MODALS.mainModal.isOpen && drawsDone(e.detail.tasks)) {
            e.preventDefault();
        }
    });


    htmx.on('htmx:after:swap', (e) => {
        const { targetId, text, failed } = readSwap(e);
        // an empty response closed the modal in before:swap, but htmx 4 still
        // fires this event for it and the dialog would reopen empty
        if (!text || failed) {
            return;
        }

        MODALS[targetId]?.show();
    });


    htmx.on('htmx:after:swap', showImage);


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
            MODALS.mainModal.hide();
        }
    });
}

document.addEventListener('DOMContentLoaded', initializeModals);
