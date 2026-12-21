// draws a chart on load and after each swap into one of its targets (a tab's, by
// default), wherever its data is on the page
function onTabContent(dataId, draw, ...targetIds) {
    const targets = targetIds.length ? targetIds : ['tab_content'];

    function drawIfShown() {
        if (document.getElementById(dataId)) {
            draw();
        }
    }

    document.addEventListener('DOMContentLoaded', drawIfShown);

    htmx.on('htmx:after:swap', function (event) {
        if (targets.includes(event.detail.ctx.target.id)) {
            drawIfShown();
        }
    });
}
