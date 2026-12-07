// draws a chart on load and after each swap into its target (a tab's, by default),
// wherever its data is on the page
function onTabContent(dataId, draw, targetId = 'tab_content') {
    function drawIfShown() {
        if (document.getElementById(dataId)) {
            draw();
        }
    }

    document.addEventListener('DOMContentLoaded', drawIfShown);

    htmx.on('htmx:after:swap', function (event) {
        if (event.detail.ctx.target.id === targetId) {
            drawIfShown();
        }
    });
}
