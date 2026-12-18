// the Summary's Income types chart, drawn on load and on each swap of its Tab

// the biggest type's share prints inside its bar, so a bar too narrow for one prints none
function dropSharesWiderThanBars() {
    const biggest = this.series[0];
    const wider = (point) => point.dataLabel && point.dataLabel.getBBox().width > point.shapeArgs.width;
    if (biggest && biggest.points.some(wider)) {
        biggest.update({ dataLabels: { enabled: false } });
    }
}

function drawSummaryIncomesTypes() {
    const chartData = JSON.parse(document.getElementById("chart-incomes-types-data").textContent);

    // the service lists the biggest type first: it takes the data hue at the bottom of
    // each stack, the rest paler steps of it; past the last step a type keeps it
    const fills = [
        "var(--skin-data)",
        "var(--skin-data-edge)",
        "var(--skin-data-tint)",
        "var(--skin-data-wash)",
        "var(--skin-data-faint)",
    ];
    const series = chartData.data.map((kind, i) => ({
        name: kind.name,
        data: kind.data.map(summaryEuros),
        color: fills[Math.min(i, fills.length - 1)],
        // the biggest type's fill is the data hue itself, so its edge is darker (Q05.12)
        borderColor: i === 0 ? "var(--skin-ink)" : "var(--skin-data)",
        dataLabels: { enabled: i === 0 },
    }));

    Highcharts.chart("chart-incomes-types-container", {
        chart: {
            type: "column",
            marginBottom: summaryPairMarginBottom(),
            events: { load: dropSharesWiderThanBars },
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
