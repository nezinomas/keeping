// no case and no marks: `islaid` finds *Išlaidas*
function foldedText(text) {
    return text.trim().normalize('NFD').replace(/\p{Mn}/gu, '').toLowerCase();
}


function rowsOf(group) {
    return [...group.querySelectorAll('.launcher__row')];
}


function isLauncherKey(event) {
    return (event.ctrlKey || event.metaKey) && !event.shiftKey && !event.altKey
        && event.key.toLowerCase() === 'k';
}


class Launcher {
    constructor(dialog, opener) {
        this.dialog = dialog;
        this.opener = opener;
        // the dialog's first control, so it takes the focus as the list opens
        this.filter = dialog.querySelector('input');
        this.groups = [...dialog.querySelectorAll('.launcher__group')];
    }

    listen() {
        this.#listenToTheOpener();
        this.#listenToTheKeys();
        this.#listenToTheFilter();
        this.#listenToThePresses();
        this.#giveWayToAnotherDialog();
    }

    #open() {
        this.filter.value = '';
        this.#narrow();
        this.dialog.showModal();
    }

    // the form that opens next gives the focus back to the button as it closes
    #handOver() {
        this.dialog.close();
        this.opener.focus();
    }

    #narrow() {
        const typed = foldedText(this.filter.value);
        this.groups.forEach((group) => {
            const rows = rowsOf(group);
            rows.forEach((row) => {
                row.hidden = !foldedText(row.textContent).includes(typed);
            });
            group.hidden = rows.every((row) => row.hidden);
        });
    }

    #pressFirst() {
        this.groups.flatMap(rowsOf).find((row) => !row.hidden)?.click();
    }

    #listenToTheOpener() {
        this.opener.addEventListener('click', () => this.#open());

        // Enter on a row leaves the focus here, where the held key would open the list
        // again
        this.opener.addEventListener('keydown', (event) => {
            if (event.repeat && event.key === 'Enter') {
                event.preventDefault();
            }
        });
    }

    #listenToTheKeys() {
        document.addEventListener('keydown', (event) => {
            if (!isLauncherKey(event)) {
                return;
            }

            event.preventDefault();
            if (!document.querySelector('dialog[open]')) {
                this.#open();
            }
        });
    }

    #listenToTheFilter() {
        this.filter.addEventListener('input', () => this.#narrow());

        this.filter.addEventListener('keydown', (event) => {
            if (event.key !== 'Enter') {
                return;
            }

            // the press would go on to the button the focus moves to
            event.preventDefault();
            if (!event.repeat) {
                this.#pressFirst();
            }
        });
    }

    #listenToThePresses() {
        // the page's own Esc shuts what lies under the list, or keeps the list open
        this.dialog.addEventListener('keydown', (event) => {
            if (event.key === 'Escape') {
                event.stopPropagation();
            }
        });

        // the backdrop's press lands on the dialog, which its parts fill; one that
        // began in the filter is a drag over its text
        let beganBeside = false;
        this.dialog.addEventListener('mousedown', (event) => {
            beganBeside = event.target === this.dialog;
        });

        this.dialog.addEventListener('click', (event) => {
            if (event.target.matches('.launcher__row')) {
                this.#handOver();
            }

            if (event.target === this.dialog && beganBeside) {
                this.dialog.close();
            }
        });
    }

    // opened again while a form was on its way: one dialog at a time
    #giveWayToAnotherDialog() {
        document.addEventListener('beforetoggle', (event) => {
            if (event.newState === 'open' && this.dialog.open) {
                this.#handOver();
            }
        }, { capture: true });
    }
}


// the button opens the list and a row closes it, so a double click's second press would
// land on what came in its place: the backdrop, or a table's row, whose form would open
function endDoubleClicksWhereTheyBegan() {
    let began = false;

    ['mousedown', 'click', 'dblclick'].forEach((type) => {
        document.addEventListener(type, (event) => {
            if (event.detail < 2) {
                began = event.target.closest('.quick-add__launch, .launcher__row') !== null;
                return;
            }

            if (began) {
                event.preventDefault();
                event.stopPropagation();
            }
        }, { capture: true });
    });
}


function initializeLauncher() {
    const dialog = document.querySelector('#launcher');
    if (!dialog) {
        return;
    }

    new Launcher(dialog, document.querySelector('.quick-add__launch')).listen();
    endDoubleClicksWhereTheyBegan();
}

document.addEventListener('DOMContentLoaded', initializeLauncher);
