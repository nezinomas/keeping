// What the Summary's charts share; the page loads it before them.

// The two charts in one row sit side by side from 1200px and share one bottom margin,
// room for their tilted years and a legend of one line; stacked, each takes its own.
var SUMMARY_PAIR_MARGIN_BOTTOM = 90;

var SUMMARY_LINE_MARKER = { symbol: "circle", radius: 3 };

function summaryPairMarginBottom() {
    return window.matchMedia("(min-width: 1200px)").matches ? SUMMARY_PAIR_MARGIN_BOTTOM : undefined;
}

// A sum in cents as euros; a Coming year's null stays a gap, which null / 100 would draw as 0.
function summaryEuros(cents) {
    return cents === null ? null : cents / 100;
}

// A shared tooltip: the year, then one line a point.
function summaryTooltipOf(points, line) {
    return [`<b>${points[0].key}</b>`, ...points.map(line)].join("<br>");
}

// Each series' sum in euros.
function summaryTooltip() {
    return summaryTooltipOf(this.points, (point) => `${point.series.name}: <b>${paperEuros(point.y)}</b>`);
}

// On each render, a bar's legend swatch inside its edge: Highcharts paints the fill
// alone; a hidden series' edge greys with its fill.
function summaryLegendEdges() {
    this.series.forEach((series) => {
        const symbol = series.legendItem?.symbol;
        if (!symbol) {
            return;
        }
        symbol.attr({
            stroke: series.visible ? series.options.borderColor : symbol.attr("fill"),
            "stroke-width": 1,
        });
    });
}

function summaryFixEdgesAndLegend() {
    paperFixEdges.call(this);
    paperDropCrowdedLabels.call(this);
    summaryLegendEdges.call(this);
}
