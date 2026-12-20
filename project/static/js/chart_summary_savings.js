// The Summary's Taupymas charts: each bar as high as its Value, Invested shown under
// Profit, and a loss year's money gone a hollow harm outline above the fill.
var FUNDS_MARKS = {
    invested: PAPER_MARK_COLOURS.data,
    profit: { color: "var(--skin-data)", borderColor: "var(--skin-data)" },
    // hollow, filled with the paper: an unpainted fill takes no pointer, so a hover
    // inside the outline opened no tooltip (A8)
    loss: { color: "var(--skin-paper)", borderColor: "var(--skin-harm)" },
};

function drawSummaryFunds() {
    const funds = JSON.parse(document.getElementById("chart-funds-data").textContent);
    funds.charts.forEach((chart) => drawFundsChart(chart, funds.names));
}

function drawFundsChart(chart, names) {
    const euros = (key) => chart[key].map(summaryEuros);
    const part = (id, name, key, extra) => ({
        id: id,
        name: name,
        data: euros(key),
        ...FUNDS_MARKS[id],
        ...extra,
    });
    const value = euros("total");
    const profitLine = (i) => {
        const name = chart.states[i] === "loss" ? names.loss : names.profit;
        const profit = summaryEuros(chart.profit[i]);
        return `${name}: <b>${paperEuros(profit)}, ${paperPercent(chart.proc[i])}</b>`;
    };

    Highcharts.chart(`chart-funds-${chart.id}-container`, {
        chart: { type: "column", events: { render: paperFixEdgesAndDropCrowdedLabels } },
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
                const i = this.points[0].point.index;
                return [
                    `<b>${this.points[0].key}</b>`,
                    `${names.value}: <b>${paperEuros(value[i])}</b>`,
                    `${names.invested}: <b>${paperEuros(summaryEuros(chart.invested[i]))}</b>`,
                    profitLine(i),
                ].join("<br>");
            },
        },
        plotOptions: {
            column: {
                stacking: "normal",
                borderWidth: 1,
                maxPointWidth: PAPER_MAX_POINT_WIDTH,
            },
        },
        series: [
            part("invested", names.invested, "invested_shown"),
            part("profit", names.profit, "profit_shown"),
            // the top of each stack: the Value printed over the bar, whatever its parts
            part("loss", names.loss, "loss", {
                // only a loss year draws the edge: a zero-high column keeps its border,
                // and Highcharts reads a point's `borderWidth: 0` as unset
                borderWidth: 0,
                data: chart.loss.map((cents, i) =>
                    chart.states[i] === "loss"
                        ? { y: summaryEuros(cents), borderWidth: 1 }
                        : 0,
                ),
                showInLegend: false,
                dataLabels: {
                    enabled: true,
                    // a stacked column's label sits inside by default: across the top
                    inside: false,
                    crop: false,
                    overflow: "allow",
                    formatter() {
                        return paperMoney(value[this.point.index]);
                    },
                },
            }),
        ],
    });
}
