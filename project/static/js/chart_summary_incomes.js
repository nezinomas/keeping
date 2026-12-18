// the Summary's Monthly incomes chart, drawn on load and on each swap of its Tab

// room right of the last year for its two figures, and how far each drops below its
// point: the salary's well under the incomes line, the incomes' just under its own
var SUMMARY_FIGURES_ROOM_PX = 44;
var SUMMARY_SALARY_FIGURE_DROP_PX = 14;
var SUMMARY_INCOMES_FIGURE_DROP_PX = 4;

function drawSummaryIncomes() {
    const chartData = JSON.parse(document.getElementById("chart-incomes-data").textContent);

    // only the last year with figures prints them; the tooltip names the rest
    const lastFigures = (y) => ({
        enabled: true,
        crop: false,
        overflow: "allow",
        align: "left",
        x: PAPER_LABEL_GAP_PX,
        y: y,
        formatter() {
            return this.point.index === chartData.figures_at ? paperMoney(this.y) : "";
        },
    });

    Highcharts.chart("chart-incomes-container", {
        chart: {
            marginBottom: summaryPairMarginBottom(),
            marginRight: SUMMARY_FIGURES_ROOM_PX,
            events: { render: paperFixEdges },
        },
        legend: { enabled: true },
        xAxis: paperCategoryAxis(chartData.categories),
        yAxis: Highcharts.merge(paperMoneyAxis(), { min: 0 }),
        tooltip: { shared: true, formatter: summaryTooltip },
        series: [{
            name: chartData.salary_title,
            data: chartData.salary.map(summaryEuros),
            type: "area",
            color: "var(--skin-data-edge)",
            fillColor: "var(--skin-data-wash)",
            marker: { enabled: false },
            dataLabels: lastFigures(SUMMARY_SALARY_FIGURE_DROP_PX),
        }, {
            name: chartData.incomes_title,
            data: chartData.incomes.map(summaryEuros),
            type: "line",
            color: "var(--skin-data)",
            marker: SUMMARY_LINE_MARKER,
            dataLabels: lastFigures(SUMMARY_INCOMES_FIGURE_DROP_PX),
        }],
    });
}
