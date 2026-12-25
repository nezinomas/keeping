// The Summary's Taupymas charts: each bar as high as its Value, Invested shown under
// Profit, and a loss year's money gone in the harm pair above it.
var FUNDS_MARKS = {
    invested: PAPER_MARK_COLOURS.data,
    profit: PAPER_MARK_COLOURS.heavy,
    loss: PAPER_MARK_COLOURS.harm,
};

function drawSummaryFunds() {
    const funds = JSON.parse(document.getElementById("chart-funds-data").textContent);
    funds.charts.forEach((chart) => drawFundsChart(chart, funds.names));
}

function drawFundsChart(chart, names) {
    const figures = fundsChartFigures(chart);

    Highcharts.chart(`chart-funds-${chart.id}-container`, {
        chart: { type: "column", events: { render: paperFixEdgesLabelsAndLegend } },
        legend: { enabled: chart.legend },
        xAxis: paperCategoryAxis(chart.categories),
        yAxis: Highcharts.merge(paperMoneyAxis(), {
            min: 0,
            // the first series at the foot of the stack
            reversedStacks: false,
            plotLines: [paperZeroRule()],
        }),
        tooltip: {
            shared: true,
            formatter() {
                const { key, point } = this.points[0];
                return [`<b>${key}</b>`, ...fundsTooltipLines(figures[point.index], names)]
                    .join("<br>");
            },
        },
        plotOptions: {
            column: {
                stacking: "normal",
                borderWidth: 1,
                maxPointWidth: PAPER_MAX_POINT_WIDTH,
            },
        },
        series: fundsChartSeries(figures, names),
    });
}

// Each year's sums and bar parts in euros, its profit's percent and whether it is a loss.
function fundsChartFigures(chart) {
    return chart.categories.map((_, i) => ({
        value: summaryEuros(chart.total[i]),
        invested: summaryEuros(chart.invested[i]),
        profit: summaryEuros(chart.profit[i]),
        percent: chart.proc[i],
        isLoss: chart.states[i] === "loss",
        investedShown: summaryEuros(chart.invested_shown[i]),
        profitShown: summaryEuros(chart.profit_shown[i]),
        lossShown: summaryEuros(chart.loss[i]),
    }));
}

function fundsTooltipLines(year, names) {
    const profitName = year.isLoss ? names.loss : names.profit;
    return [
        `${names.value}: <b>${paperEuros(year.value)}</b>`,
        `${names.invested}: <b>${paperEuros(year.invested)}</b>`,
        `${profitName}: <b>${paperEuros(year.profit)}, ${paperPercent(year.percent)}</b>`,
    ];
}

function fundsChartSeries(figures, names) {
    return [
        {
            id: "invested",
            name: names.invested,
            data: figures.map((year) => year.investedShown),
            ...FUNDS_MARKS.invested,
        },
        {
            id: "profit",
            name: names.profit,
            data: figures.map((year) => year.profitShown),
            ...FUNDS_MARKS.profit,
        },
        // the top of each stack: the Value printed over the bar, whatever its parts
        {
            id: "loss",
            name: names.loss,
            // only a loss year draws the edge: a zero-high column keeps its border,
            // and Highcharts reads a point's `borderWidth: 0` as unset
            borderWidth: 0,
            data: figures.map((year) =>
                year.isLoss ? { y: year.lossShown, borderWidth: 1 } : 0,
            ),
            ...FUNDS_MARKS.loss,
            showInLegend: false,
            dataLabels: {
                enabled: true,
                // a stacked column's label sits inside by default: across the top
                inside: false,
                crop: false,
                overflow: "allow",
                formatter() {
                    return paperMoney(figures[this.point.index].value);
                },
            },
        },
    ];
}
