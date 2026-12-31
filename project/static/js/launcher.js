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


// a held key's repeat goes to what the first press left the focus on
function stopHeldEnter(event) {
    if (event.repeat && event.key === 'Enter') {
        event.preventDefault();
    }
}


class Launcher {
    constructor(dialog, opener) {
        this.dialog = dialog;
        this.opener = opener;
        // it takes the focus as the list opens; on a phone, where it is hidden, the close
        // button does
        this.filter = dialog.querySelector('input');
        this.groups = [...dialog.querySelectorAll('.launcher__group')];
    }

    listen() {
        this.#listenToTheOpener();
        this.#listenToTheKeys();
        this.#listenToTheFilter();
        this.#listenToThePresses();
        this.#giveWayToAnotherDialog();
        this.#shutOnATurn();
    }

    #open() {
        this.filter.value = '';
        this.#narrow();
        // a menu the list would hide gives the focus back to its button
        document.querySelector(':popover-open')?.hidePopover();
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
        // again; Enter here leaves it on a phone's close button
        this.opener.addEventListener('keydown', stopHeldEnter);
        this.dialog.addEventListener('keydown', stopHeldEnter);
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

        // the backdrop's press lands on the dialog, as one on a phone's blank foot does;
        // one that began in the filter is a drag over its text
        let beganBeside = false;
        this.dialog.addEventListener('mousedown', (event) => {
            beganBeside = this.#isBeside(event);
        });

        this.dialog.addEventListener('click', (event) => {
            if (event.target.matches('.launcher__row, .launcher__own .quick-add__pill')) {
                this.#handOver();
            }

            if (event.target.matches('.launcher__close')) {
                this.dialog.close();
            }

            if (beganBeside && this.#isBeside(event)) {
                this.dialog.close();
            }
        });
    }

    #isBeside(event) {
        const box = this.dialog.getBoundingClientRect();
        const isOver = event.clientX >= box.left && event.clientX <= box.right
            && event.clientY >= box.top && event.clientY <= box.bottom;

        return event.target === this.dialog && !isOver;
    }

    // a phone's sheet and the wide list each have parts the other hides, the focused one
    // among them
    #shutOnATurn() {
        window.matchMedia('(min-width: 768px)').addEventListener('change', () => {
            this.dialog.close();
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


// a menu's button opens it and the held key's repeat, a click too, would shut it
function keepAMenuOpenUnderAHeldEnter() {
    document.addEventListener('keydown', (event) => {
        if (event.target.closest('[popovertarget]')) {
            stopHeldEnter(event);
        }
    });
}


// a double click's second press would shut the menu the first opened, or land on what came
// in a pressed button's place: the backdrop, or a table's row, whose form would open
function endDoubleClicksWhereTheyBegan() {
    let began = false;

    ['mousedown', 'click', 'dblclick'].forEach((type) => {
        document.addEventListener(type, (event) => {
            if (event.detail < 2) {
                began = event.target.closest(
                    '.quick-add__launch, .launcher button, .launcher a, [popovertarget]'
                ) !== null;
                return;
            }

            if (began) {
                event.preventDefault();
                event.stopPropagation();
            }
        }, { capture: true });
    });
}


// two sign-ups sent together both find the name free, and the second fails to save
function sendAVisitorsFormOnce() {
    let isSent = false;

    // a refused form comes back with the focus in it, under the key still held
    document.addEventListener('keydown', (event) => {
        if (event.target.closest('.login-form')) {
            stopHeldEnter(event);
        }
    });

    document.addEventListener('submit', (event) => {
        if (!event.target.matches('.login-form')) {
            return;
        }

        if (isSent) {
            event.preventDefault();
            return;
        }
        // a browser that tells of no `navigate` is taken to leave the page
        isSent = !window.navigation;
    });

    // Chrome answers a Ctrl or Shift press in a new tab: this page stays
    window.navigation?.addEventListener('navigate', ({ formData }) => {
        isSent ||= formData !== null;
    });

    // the browser's Stop leaves the form on the page
    window.navigation?.addEventListener('navigateerror', () => {
        isSent = false;
    });

    // Back may bring the page from the browser's memory, still marked as sent
    window.addEventListener('pageshow', (event) => {
        if (event.persisted) {
            isSent = false;
        }
    });
}


function initializeLauncher() {
    const dialog = document.querySelector('#launcher');
    if (!dialog) {
        return;
    }

    new Launcher(dialog, document.querySelector('.quick-add__launch')).listen();
}

document.addEventListener('DOMContentLoaded', initializeLauncher);
document.addEventListener('DOMContentLoaded', keepAMenuOpenUnderAHeldEnter);
document.addEventListener('DOMContentLoaded', endDoubleClicksWhereTheyBegan);
// at once: a form still loading takes the held key
sendAVisitorsFormOnce();
