// The Summary's Saved chart.

// it prints no figure, so its render drops none
function savedChartEdges() {
    paperFixEdges.call(this);
    paperLegendEdges.call(this);
}

function drawSummarySaved() {
    const chartData = JSON.parse(
        document.getElementById("chart-saved-data").textContent
    );
    const paper = paperTwoPanes();
    // the savings bar as wide as its income bar, over its foot (Q06.5)
    const bar = (name, data, mark) => ({
        type: "column",
        name: name,
        data: data.map(summaryEuros),
        grouping: false,
        borderWidth: 1,
        pointPadding: 0.1,
        maxPointWidth: PAPER_MAX_POINT_WIDTH,
        ...mark,
    });

    Highcharts.chart("chart-saved-container", Highcharts.merge(paper.base, {
        chart: { events: { render: savedChartEdges } },
        legend: { enabled: true },
        tooltip: { formatter: summaryTooltip },
        xAxis: paper.xAxis(chartData.categories),
        yAxis: Highcharts.merge(paperMoneyAxis(), {
            min: 0,
            title: Highcharts.merge(PAPER_PANE_TITLE, {
                text: chartData.amounts_title,
            }),
        }),
        series: [
            bar(chartData.incomes_title, chartData.incomes, PAPER_MARK_COLOURS.data),
            bar(chartData.savings_title, chartData.savings, PAPER_MARK_COLOURS.heavy),
        ],
    }));
}
