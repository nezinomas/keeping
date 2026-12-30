// the seldom sections are drawn twice, in the bar and in *Daugiau*: each is hidden in one
// of the two, and the bar keeps those it has room for
class MainMenu {
    constructor(nav) {
        this.nav = nav;
        const tiers = nav.querySelectorAll('.nav-tier');
        this.first = tiers[0];
        this.often = tiers[1];
        this.seldom = tiers[2];
        this.last = tiers[3];
        this.items = [...this.seldom.children];
        this.more = this.items.pop();
        this.columns = this.items.map((item) => this.#columnOf(item));
    }

    // a swapped month, a window, a zoom or a late webfont changes one of the three. The
    // user's tier is not among them: fit() resizes it, which an observer reports as an error
    listen() {
        const observer = new ResizeObserver(() => this.fit());
        [this.nav, this.first, this.often].forEach((box) => observer.observe(box));
    }

    fit() {
        const focused = this.seldom.querySelector(':focus');
        let count = this.items.length;
        this.#show(count);
        while (count > 0 && !this.#hasRoom()) {
            count -= 1;
            this.#show(count);
        }
        this.#shutHiddenMenu();
        if (focused && !focused.checkVisibility()) {
            this.#handOnTheFocus(focused);
        }
    }

    #columnOf(item) {
        const { href } = item.querySelector('a');
        return [...this.more.querySelectorAll('.nav-more > div')]
            .find((column) => column.querySelector('a').href === href);
    }

    #show(count) {
        this.items.forEach((item, index) => {
            item.hidden = index >= count;
            this.columns[index].hidden = index < count;
        });
        this.more.hidden = count === this.items.length;
    }

    // the user's tier stands at the right edge: with no room left it touches the sections
    // and shrinks. Under a pixel is a zoom's rounding, not room
    #hasRoom() {
        return this.last.getBoundingClientRect().left
            - this.seldom.getBoundingClientRect().right >= 1;
    }

    #shutHiddenMenu() {
        this.seldom.querySelector('[hidden] > :popover-open')?.hidePopover();
    }

    // from a section to *Daugiau*, inside an open *Daugiau* to the first section left there,
    // and from one no longer drawn to its last section
    #handOnTheFocus(lost) {
        let heir = this.more;
        if (heir.contains(lost)) {
            heir = this.columns.find((column) => !column.hidden) ?? this.items.at(-1);
        }
        heir.firstElementChild.focus({ preventScroll: true });
    }
}

// called right after the menu's markup, before its first paint
function startMainMenu() {
    const menu = new MainMenu(document.querySelector('#main-nav'));
    menu.fit();
    menu.listen();
}
