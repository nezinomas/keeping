// The Summary's Saved chart.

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
        chart: { events: { render: paperFixEdgesLabelsAndLegend } },
        legend: { enabled: true },
        tooltip: {
            formatter() {
                const savings = this.points.find((point) => point.series.options.id === "savings");
                const share = savings ? chartData.share_figures[savings.point.index] : "";
                const shareLine = share ? `<br>${chartData.share_title}: <b>${share}</b>` : "";
                return summaryTooltip.call(this) + shareLine;
            },
        },
        xAxis: paper.xAxis(chartData.categories),
        yAxis: Highcharts.merge(paperMoneyAxis(), {
            min: 0,
            title: Highcharts.merge(PAPER_PANE_TITLE, {
                text: chartData.amounts_title,
            }),
        }),
        series: [
            bar(chartData.incomes_title, chartData.incomes, PAPER_MARK_COLOURS.data),
            {
                id: "savings",
                ...bar(chartData.savings_title, chartData.savings, PAPER_MARK_COLOURS.heavy),
                dataLabels: {
                    enabled: true,
                    crop: false,
                    overflow: "allow",
                    formatter() {
                        return chartData.share_labels[this.point.index];
                    },
                },
            },
        ],
    }));
}
