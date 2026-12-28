// Detali's address holds the order of each table sorted; the open Tab's button and a
// save's reload load that address
(() => {
    // a Tab drawn meanwhile took the table away: its answer has no address to push
    htmx.on('htmx:after:request', function (event) {
        if (!event.detail.ctx.target.isConnected) {
            event.preventDefault();
        }
    });

    // a Type table's sort loads the table alone: of two pressed together, only the page
    // knows both, so it names the address
    htmx.on('htmx:before:history:update', function (event) {
        const { sourceElement, history } = event.detail;
        const field = sourceElement.closest('.sorted-table')?.querySelector('input[type=hidden]');
        if (!field) {
            return;
        }

        const order = new URL(history.path, location.href).searchParams.get('order');
        // the login page, answered in place of the table
        if (!order) {
            event.preventDefault();
            return;
        }

        const address = new URL(location.href);
        address.searchParams.set(field.name, order);
        history.path = address.pathname + address.search;
        giveTheOpenTab(history.path);
    });

    document.addEventListener('DOMContentLoaded', () => giveTheOpenTab(pageAddress()));
    htmx.on('htmx:after:swap', function (event) {
        // a table gone as it settled: the Tab drawn since still carries the old one's name
        if (event.detail.ctx.target.isConnected) {
            giveTheOpenTab(pageAddress());
        }
    });

    function pageAddress() {
        return location.pathname + location.search;
    }

    function giveTheOpenTab(address) {
        // a login page drawn into the Tab leaves none open
        const open = document.getElementById('tab-reload')?.dataset.tab;
        if (open) {
            // the reload too: a table a delete took away has no field to send its order
            for (const id of [`tab-${open}`, 'tab-reload']) {
                document.getElementById(id).setAttribute('hx-get', address);
            }
        }
    }
})();
