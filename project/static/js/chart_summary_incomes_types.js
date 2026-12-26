// the Summary's Income types chart, drawn on load and on each swap of its Tab

// on each render, as a redraw shows what it hid: a bar too narrow for its share hides
// every year's (Q05.9), a bar too short for its own that year's (Q05.21)
function dropSharesBarsCannotHold() {
    const biggest = this.series[0];
    if (!biggest) {
        return;
    }
    const labelled = biggest.points.filter((point) => point.dataLabel);
    const tooNarrow = labelled.some((point) => point.dataLabel.getBBox().width > point.shapeArgs.width);
    const dropped = tooNarrow
        ? labelled
        : labelled.filter((point) => point.dataLabel.getBBox().height > point.shapeArgs.height);
    dropped.forEach((point) => point.dataLabel.hide());
}

function summaryIncomesTypesRender() {
    dropSharesBarsCannotHold.call(this);
    paperLegendEdges.call(this);
}

// the service lists the biggest type first: the light tint at the bottom of each stack,
// then the heavy tint, then a hue per type (sass.md *Default chart colours*)
var SUMMARY_TYPE_MARKS = [
    PAPER_MARK_COLOURS.data,
    PAPER_MARK_COLOURS.heavy,
    { color: "var(--skin-type-0-tint)", borderColor: "var(--skin-type-0)" },
    { color: "var(--skin-type-1-tint)", borderColor: "var(--skin-type-1)" },
    { color: "var(--skin-type-2-tint)", borderColor: "var(--skin-type-2)" },
];

// past the hues, an ink-faint step each type: each keeps this share of the last
// one's, the rest paper, so every step is paler and none turns blank
var SUMMARY_PALER_STEP_KEEPS = 0.6;

// a type's fill, as `$bar-alpha` tints the hues' fills (`--skin-type-N-tint`)
var SUMMARY_TYPE_FILL_PERCENT = 50;

function summaryTypeMark(i) {
    const hues = SUMMARY_TYPE_MARKS.length;
    if (i < hues) {
        return SUMMARY_TYPE_MARKS[i];
    }
    const keeps = Math.round(100 * SUMMARY_PALER_STEP_KEEPS ** (i - hues));
    const edge = `color-mix(in srgb, var(--skin-ink-faint) ${keeps}%, var(--skin-paper))`;
    return {
        color: `color-mix(in srgb, ${edge} ${SUMMARY_TYPE_FILL_PERCENT}%, transparent)`,
        borderColor: edge,
    };
}

function drawSummaryIncomesTypes() {
    const chartData = JSON.parse(document.getElementById("chart-incomes-types-data").textContent);
    const series = chartData.data.map((kind, i) => ({
        name: kind.name,
        data: kind.data.map(summaryEuros),
        ...summaryTypeMark(i),
        dataLabels: { enabled: i === 0 },
    }));

    Highcharts.chart("chart-incomes-types-container", {
        chart: {
            type: "column",
            marginBottom: summaryPairMarginBottom(),
            events: { render: summaryIncomesTypesRender },
        },
        legend: { enabled: true },
        xAxis: { categories: chartData.categories },
        yAxis: {
            min: 0,
            title: { text: "" },
            reversedStacks: false,
            labels: { formatter() { return `${this.value}%`; } },
        },
        tooltip: {
            shared: true,
            formatter() {
                return summaryTooltipOf(this.points, (point) =>
                    `${point.series.name}: <b>${paperShare(point.y, point.total)}</b>, ${paperEuros(point.y)}`,
                );
            },
        },
        plotOptions: {
            column: {
                stacking: "percent",
                borderWidth: 1,
                dataLabels: {
                    verticalAlign: "bottom",
                    y: -PAPER_LABEL_GAP_PX,
                    // no share in a year the biggest type earned nothing (Q05.15)
                    formatter() {
                        return chartData.share_shown[this.point.index]
                            ? paperShare(this.y, this.total)
                            : "";
                    },
                },
            },
        },
        series: series,
    });
}
