// The Summary's Saved chart: the incomes bar an edge alone, so the savings inside it
// read darker (Q06.9), its legend dot an edge too (`.saved-incomes`, skin/_chart.scss)
var SAVED_INCOMES_MARK = {
    color: "none",
    borderColor: "var(--skin-data-edge)",
    className: "saved-incomes",
};

function drawSummarySaved() {
    const chartData = JSON.parse(
        document.getElementById("chart-saved-data").textContent
    );
    const paper = paperTwoPanes();
    // the savings bar as wide as its income bar, over its foot (Q06.5)
    const bar = (name, data, mark) => ({
        type: "column",
        yAxis: 0,
        name: name,
        data: data.map(summaryEuros),
        grouping: false,
        borderWidth: 1,
        pointPadding: 0.1,
        maxPointWidth: PAPER_MAX_POINT_WIDTH,
        ...mark,
    });
    const tipLine = (point) =>
        point.series.options.id === "share"
            ? `${point.series.name}: <b>${paperPercent(point.y)}</b>`
            : `${point.series.name}: <b>${paperEuros(point.y)}</b>`;

    Highcharts.chart("chart-saved-container", Highcharts.merge(paper.base, {
        chart: { events: { render: paperFixEdgesAndDropCrowdedLabels } },
        legend: { enabled: true },
        tooltip: {
            formatter() {
                return summaryTooltipOf(this.points, tipLine);
            },
        },
        xAxis: paper.xAxis(chartData.categories),
        yAxis: [
            Highcharts.merge(paper.paneTop, paperMoneyAxis(), {
                title: { text: chartData.amounts_title },
            }),
            Highcharts.merge(paper.paneBottom, {
                tickInterval: 25,
                title: { text: chartData.shares_title },
            }),
        ],
        series: [
            bar(chartData.incomes_title, chartData.incomes, SAVED_INCOMES_MARK),
            bar(chartData.savings_title, chartData.savings, PAPER_MARK_COLOURS.data),
            Highcharts.merge(paper.bottomBars, {
                id: "share",
                name: chartData.share_title,
                borderWidth: 1,
                ...PAPER_MARK_COLOURS.data,
                data: chartData.shares,
                dataLabels: {
                    // a year with incomes and no savings draws its 0 bar with no
                    // figure (Q39)
                    formatter() {
                        return chartData.states[this.point.index] === "saved"
                            ? Highcharts.numberFormat(this.y, 1)
                            : "";
                    },
                },
            }),
        ],
    }));
}
