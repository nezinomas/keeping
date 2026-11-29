// Planas' Plan chart, a bar per type and its plan as a mark, on `chart_paper.js`; the
// service gives each bar its state, this table the state's fill and edge
var PLAN_STATE_COLOURS = {
    within: PAPER_MARK_COLOURS.data,
    near: { color: "var(--skin-harm-pale)", borderColor: "var(--skin-harm-soft)" },
    over: PAPER_MARK_COLOURS.harm,
};

// a row per type, a bar and its plan mark in it, with room above the mark for the plan's
// figure; the axis' room under the rows, and room past the longest reach for the fact's
var PLAN_ROW_PX = 46;
var PLAN_BAR_PX = 18;
var PLAN_MARK_PX = 26;
var PLAN_AXIS_PX = 60;
var PLAN_LABEL_ROOM_PX = 60;
var PLAN_LABEL_GAP_PX = 6;

// A fact within plan sits inside its bar's end when the bar fits it, as the legacy chart
// drew it, any other past its bar or plan mark; each on its bar's middle
function placeFactLabels() {
    const axis = this.yAxis[0];
    const rows = this.xAxis[0];
    const start = axis.toPixels(0, true);
    this.series[0].points.forEach((point) => {
        const label = point.dataLabel;
        const end = axis.toPixels(point.y, true);
        const width = label.getBBox().width;
        // the text's own box, as the label's holds padding under the figures
        const text = label.text.element.getBBox();
        let x = axis.toPixels(Math.max(point.y, point.target), true) + PLAN_LABEL_GAP_PX;
        const fits = end - start >= width + 2 * PLAN_LABEL_GAP_PX;
        if (point.options.planState === "within" && fits) {
            x = end - PLAN_LABEL_GAP_PX - width;
        }
        label.attr({ x: x, y: rows.toPixels(point.x, true) - text.y - text.height / 2 });
    });
}

// A plan's figure sits centred over its mark, but never left of the plot, where a mark
// near 0 on a phone would push it over the axis
function keepPlanFiguresInPlot() {
    this.series[1].points.forEach((point) => {
        if (point.dataLabel.x < 0) {
            point.dataLabel.attr({ x: 0 });
        }
    });
}

function drawPlanChart() {
    const chartData = JSON.parse(document.getElementById("chart-plan-data").textContent);
    const facts = chartData.fact.map((point) => ({
        y: point.y / 100,
        target: point.target / 100,
        // Highcharts keeps a point's own `state` for its hover
        planState: point.state,
        ...PLAN_STATE_COLOURS[point.state],
    }));

    Highcharts.chart("chart-plan-container", {
        chart: {
            inverted: true,
            height: PLAN_ROW_PX * chartData.categories.length + PLAN_AXIS_PX,
            marginRight: PLAN_LABEL_ROOM_PX,
            events: {
                render() {
                    placeFactLabels.call(this);
                    keepPlanFiguresInPlot.call(this);
                },
            },
        },
        legend: { enabled: false },
        xAxis: paperCategoryAxis(chartData.categories),
        yAxis: paperMoneyAxis(),
        tooltip: {
            headerFormat: "<b>{point.key}</b><br>",
            pointFormatter() {
                return `${chartData.factTitle}: <b>${paperEuros(this.y)}</b><br>`
                    + `${chartData.targetTitle}: <b>${paperEuros(this.target)}</b>`;
            },
        },
        series: [{
            type: "bullet",
            name: chartData.factTitle,
            data: facts,
            pointWidth: PLAN_BAR_PX,
            borderWidth: 1,
            borderRadius: 0,
            targetOptions: {
                borderWidth: 0,
                height: 2,
                color: "var(--skin-ink)",
                width: `${(100 * PLAN_MARK_PX) / PLAN_BAR_PX}%`,
            },
            dataLabels: {
                enabled: true,
                crop: false,
                overflow: "allow",
                align: "left",
                // the reading, in ink over the plan's muted figure
                color: "var(--skin-ink)",
                formatter() { return paperWhole(this.y); },
            },
        }, {
            // the plan's figure above its mark; a plan of 0 has none
            type: "scatter",
            name: chartData.targetTitle,
            // the theme's 2px series line would join the figures
            lineWidth: 0,
            data: facts.flatMap((point, x) => (point.target ? [{ x: x, y: point.target }] : [])),
            marker: { enabled: false },
            enableMouseTracking: false,
            dataLabels: {
                enabled: true,
                crop: false,
                overflow: "allow",
                verticalAlign: "bottom",
                y: -PLAN_MARK_PX / 2,
                formatter() { return paperWhole(this.y); },
            },
        }],
    });
}
