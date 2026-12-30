// hx-sync's replace loses the second of three requests: a cancelled one's end clears
// the running one's place in htmx's queue, so the third leaves it to land last
(() => {
    const TAB_QUEUE = '#tab_content:replace';
    const TAB_SAVE = '#tab_content:drop';
    const latest = new Map();
    const queueOf = new WeakMap();
    let reloadWaits = false;
    // the load a held reload found running: it may have read before the save
    let earlyLoad;

    // the load a save should be dropped for may be the one htmx has lost
    htmx.on('htmx:config:request', function (event) {
        if (event.detail.ctx.sourceElement.matches(`[hx-sync="${TAB_SAVE}"]`) && latest.has(TAB_QUEUE)) {
            event.preventDefault();
        }
    });

    // a save's reload asks for the Tab on the page: sent while another loads, it would
    // draw the old one back
    htmx.on('htmx:config:request', function (event) {
        const ctx = event.detail.ctx;
        const loading = latest.get(TAB_QUEUE);

        if (isTabReload(ctx) && loading && !isTabReload(loading)) {
            reloadWaits = true;
            earlyLoad = loading;
            event.preventDefault();
        } else if (partsHoldItsState() && aPartLoads() && asksForTheOpenTab(ctx)) {
            // the part still loading draws the state to ask with; the open Tab's button,
            // pressed last, wins over another Tab's load
            loading?.request.abort();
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
            const overtaken = latest.get(sync);
            if (overtaken) {
                overtaken.request.abort();
                // the press may fail, or draw a part of the Tab alone
                reloadWaits ||= isTabReload(overtaken);
            }
            // the open Tab asked for with a part's old field would draw the part back
            const loading = latest.get(TAB_QUEUE);
            if (loading && partsHoldItsState() && asksForTheOpenTab(loading)) {
                loading.request.abort();
                reloadWaits = true;
            }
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

        // an answer that is no Tab, drawn in its place, leaves none to mark or ask for
        const listener = document.getElementById('tab-reload');
        if (!listener) {
            return;
        }

        if (queue === TAB_QUEUE) {
            // the click marked its Tab before the load
            Alpine.$data(listener).tab = listener.dataset.tab;
        }

        if (reloadWaits && !latest.has(TAB_QUEUE)) {
            reloadWaits = false;
            if (!drewTheSavedTab(ctx)) {
                reloadTheTab();
            }
        }
    });

    // htmx pushes a refused press's address too, though it draws nothing, and one already
    // shown, which Back would have to leave twice
    htmx.on('htmx:before:history:update', function (event) {
        const { history, response } = event.detail;
        const isShown = new URL(history.path, location.href).href === location.href;
        if (!response.raw.ok || isShown) {
            event.preventDefault();
        }
    });

    // nor is its title the drawn Tab's: htmx sets it after this event
    htmx.on('htmx:after:swap', function (event) {
        const ctx = event.detail.ctx;
        if (!ctx.response.raw.ok) {
            ctx.title = '';
        }
    });

    // htmx sends the document the event of a control the drawn Tab took off the page
    htmx.on('reload', function (event) {
        if (event.target === document) {
            htmx.trigger(document.body, 'reload');
        }
    });

    function isTabReload(ctx) {
        return ctx.sourceElement.id === 'tab-reload';
    }

    // the reload sends their fields, which each part's own load changes
    function partsHoldItsState() {
        return document.getElementById('tab-reload')?.hasAttribute('hx-include');
    }

    // one that a Tab drawn since took off the page changes nothing
    function aPartLoads() {
        return [...latest].some(([queue, part]) => queue !== TAB_QUEUE && part.target.isConnected);
    }

    function asksForTheOpenTab(ctx) {
        const open = document.getElementById('tab-reload').dataset.tab;
        return isTabReload(ctx) || ctx.sourceElement.id === `tab-${open}`;
    }

    function drewTheSavedTab(ctx) {
        return ctx !== earlyLoad
            && ctx.target.id === 'tab_content'
            && ctx.status === 'swapped'
            && ctx.response.raw.ok;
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
