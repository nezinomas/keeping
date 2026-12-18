// the Summary's Income types chart, drawn on load and on each swap of its Tab

// the biggest type's share prints inside its bar: a bar too narrow for one prints
// none in any year (Q05.9), a bar too short for its own drops that year's (Q05.21)
function dropSharesBarsCannotHold() {
    const biggest = this.series[0];
    if (!biggest) {
        return;
    }
    const labelled = biggest.points.filter((point) => point.dataLabel);
    if (labelled.some((point) => point.dataLabel.getBBox().width > point.shapeArgs.width)) {
        biggest.update({ dataLabels: { enabled: false } });
        return;
    }
    labelled
        .filter((point) => point.dataLabel.getBBox().height > point.shapeArgs.height)
        .forEach((point) => point.dataLabel.hide());
}

// the sixth type on: each keeps this share of the last one's fill, the rest paper, so
// every step is paler and none turns blank
var SUMMARY_PALER_STEP_KEEPS = 0.6;

function drawSummaryIncomesTypes() {
    const chartData = JSON.parse(document.getElementById("chart-incomes-types-data").textContent);

    // the service lists the biggest type first: it takes the data hue at the bottom of
    // each stack, the rest paler steps of it
    const fills = [
        "var(--skin-data)",
        "var(--skin-data-edge)",
        "var(--skin-data-tint)",
        "var(--skin-data-wash)",
        "var(--skin-data-faint)",
    ];
    const last = fills.length - 1;
    const fillOf = (i) => i <= last
        ? fills[i]
        : `color-mix(in srgb, ${fills[last]} ${100 * SUMMARY_PALER_STEP_KEEPS ** (i - last)}%, var(--skin-paper))`;
    const series = chartData.data.map((kind, i) => ({
        name: kind.name,
        data: kind.data.map(summaryEuros),
        color: fillOf(i),
        // the biggest type's fill is the data hue itself, so its edge is darker (Q05.12)
        borderColor: i === 0 ? "var(--skin-ink)" : "var(--skin-data)",
        dataLabels: { enabled: i === 0 },
    }));

    Highcharts.chart("chart-incomes-types-container", {
        chart: {
            type: "column",
            marginBottom: summaryPairMarginBottom(),
            events: { load: dropSharesBarsCannotHold },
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
                    `${point.series.name}: <b>${Highcharts.numberFormat(point.percentage, 1)}%</b>, ${paperEuros(point.y)}`,
                );
            },
        },
        plotOptions: {
            column: {
                stacking: "percent",
                borderWidth: 1,
                dataLabels: {
                    color: "var(--skin-paper)",
                    verticalAlign: "bottom",
                    y: -PAPER_LABEL_GAP_PX,
                    // no share in a year the biggest type earned nothing (Q05.15)
                    formatter() {
                        return chartData.share_shown[this.point.index]
                            ? `${Highcharts.numberFormat(this.percentage, 1)}%`
                            : "";
                    },
                },
            },
        },
        series: series,
    });
}
