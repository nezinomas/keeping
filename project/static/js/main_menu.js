// the sections are drawn twice, in the bar and in *Daugiau*: each is hidden in one of the
// two, and the bar keeps those it has room for, the last ones leaving first
class MainMenu {
    constructor(nav) {
        this.nav = nav;
        // between the year's tier and the user's, a tier for each group with a section
        const tiers = [...nav.querySelectorAll('.nav-tier')];
        this.first = tiers.shift();
        this.last = tiers.pop();
        this.items = tiers.flatMap((tier) => [...tier.children]);
        this.more = this.items.pop();
        this.columns = this.items.map((item) => this.#columnOf(item));
    }

    // a swapped month, a window or a zoom changes the bar or its first tier
    listen() {
        const observer = new ResizeObserver(() => this.fit());
        [this.nav, this.first].forEach((box) => observer.observe(box));

        // a late webfont. Fitted a frame later: a section hidden while another's own change
        // is answered is reported as an error
        const sections = new ResizeObserver(() => requestAnimationFrame(() => this.fit()));
        this.items.forEach((item) => sections.observe(item));
    }

    fit() {
        const focused = this.nav.querySelector(':focus');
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
            - this.more.parentElement.getBoundingClientRect().right >= 1;
    }

    #shutHiddenMenu() {
        this.nav.querySelector('.nav-tier > [hidden] > :popover-open')?.hidePopover();
    }

    // from a section or a turned phone's ☰ to *Daugiau*, inside an open *Daugiau* to the
    // first section left there, and from one no longer drawn to its last section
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
