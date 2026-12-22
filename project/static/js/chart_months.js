// amounts arrive in euro, last year's series first
function chartMonths(idData, idContainer) {
    const chartData = JSON.parse(
        document.getElementById(idData).textContent
    );

    Highcharts.chart(idContainer, {
        chart: {
            type: "column",
            events: { render: paperLegendEdges },
        },
        legend: {
            enabled: true,
        },
        xAxis: {
            categories: chartData.categories,
        },
        yAxis: paperMoneyAxis(),
        tooltip: {
            shared: true,
            valueDecimals: 2,
            valueSuffix: "€",
        },
        series: chartData.series.map(function (series, index) {
            let marks = PAPER_MARK_COLOURS.thisYear;
            if (index === 0) {
                marks = PAPER_MARK_COLOURS.lastYear;
            }
            return Object.assign({}, series, marks, {
                borderWidth: 1,
            });
        }),
    });
}
