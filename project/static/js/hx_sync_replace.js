// hx-sync's replace loses the second of three requests: a cancelled one's end clears
// the running one's place in htmx's queue, so the third leaves it to land last
(() => {
    const TAB_QUEUE = '#tab_content:replace';
    const TAB_SAVE = '#tab_content:drop';
    const latest = new Map();
    const queueOf = new WeakMap();
    let reloadWaits = false;

    // the load a save should be dropped for may be the one htmx has lost
    htmx.on('htmx:config:request', function (event) {
        if (event.detail.ctx.sourceElement.matches(`[hx-sync="${TAB_SAVE}"]`) && latest.has(TAB_QUEUE)) {
            event.preventDefault();
        }
    });

    // a save's reload asks for the Tab on the page: sent while another loads, it would
    // draw the old one back
    htmx.on('htmx:config:request', function (event) {
        const loading = latest.get(TAB_QUEUE);

        if (isTabReload(event.detail.ctx) && loading && !isTabReload(loading)) {
            reloadWaits = true;
            event.preventDefault();
        }
    });

    htmx.on('htmx:before:request', function (event) {
        const ctx = event.detail.ctx;
        const sync = ctx.sourceElement.getAttribute('hx-sync')
            ?? ctx.sourceElement.closest('[hx-sync\\:inherited]')?.getAttribute('hx-sync:inherited');

        // an id is one queue; `this:replace` would be one for each element
        if (/^#.+:replace$/.test(sync)) {
            latest.get(sync)?.request.abort();
            queueOf.set(ctx, sync);
            latest.set(sync, ctx);
        }
    });

    htmx.on('htmx:finally:request', function (event) {
        const ctx = event.detail.ctx;
        const queue = queueOf.get(ctx);

        if (latest.get(queue) !== ctx) {
            return;
        }
        latest.delete(queue);

        // the Tab now drawn may have been read before the save was stored
        if (queue === TAB_QUEUE && reloadWaits) {
            reloadWaits = false;
            reloadTheTab();
        }
    });

    function isTabReload(ctx) {
        return ctx.sourceElement.id === 'tab-reload';
    }

    function reloadTheTab() {
        // a form saved into the Tab may be half typed
        if (document.querySelector(`[hx-sync="${TAB_SAVE}"]`)) {
            return;
        }

        const source = document.getElementById('tab-reload');
        htmx.ajax('GET', source.getAttribute('hx-get'), { source, target: '#tab_content' });
    }
})();
