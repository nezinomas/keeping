// the Summary's Incomes and expenses chart, drawn on load and on each swap of its Tab
function drawSummaryBalance() {
    const chartData = JSON.parse(
        document.getElementById("chart-balance-data").textContent
    );
    const paper = paperTwoPanes();
    const states = chartData.year_net_states;
    const marks = {
        deficit: PAPER_MARK_COLOURS.harm,
        surplus: PAPER_MARK_COLOURS.data,
        even: PAPER_MARK_COLOURS.data,
    };
    const line = (name, data, colour) => ({
        type: "line",
        yAxis: 0,
        name: name,
        data: data.map(summaryEuros),
        color: colour,
        marker: SUMMARY_LINE_MARKER,
    });

    Highcharts.chart("chart-balance-container", Highcharts.merge(paper.base, {
        chart: { events: { render: paperFixEdgesAndDropCrowdedLabels } },
        legend: { enabled: true },
        tooltip: { formatter: summaryTooltip },
        xAxis: paper.xAxis(chartData.categories),
        yAxis: [
            Highcharts.merge(paper.paneTop, paperMoneyAxis(), {
                title: { text: chartData.amounts_title },
            }),
            // a deficit bar falls under the zero rule, so the pane is not pinned at 0
            Highcharts.merge(paper.paneBottom, {
                min: null,
                startOnTick: false,
                // room under the lowest deficit bar for its figure
                minPadding: 0.6,
                gridLineWidth: 0,
                labels: { enabled: false },
                plotLines: [paperZeroRule()],
                title: { text: chartData.year_net_title },
            }),
        ],
        series: [
            line(chartData.incomes_title, chartData.incomes, "var(--skin-data)"),
            line(chartData.expenses_title, chartData.expenses, "var(--skin-harm)"),
            Highcharts.merge(paper.bottomBars, {
                name: chartData.year_net_title,
                borderWidth: 1,
                data: chartData.year_net.map((cents, i) => ({
                    y: summaryEuros(cents),
                    ...marks[states[i]],
                })),
                dataLabels: {
                    color: "var(--skin-ink)",
                    // an even year draws its 0 bar with no figure (Q41)
                    formatter() {
                        return states[this.point.index] === "even" ? "" : paperMoney(this.y);
                    },
                },
            }),
        ],
    }));
}
