// the Summary's Incomes and expenses chart, drawn on load and on each swap of its Tab
function drawSummaryBalance() {
    const chartData = JSON.parse(
        document.getElementById("chart-balance-data").textContent
    );

    // cents to euros, each series its own length
    chartData.incomes = chartData.incomes.map((cents) => cents / 100);
    chartData.expenses = chartData.expenses.map((cents) => cents / 100);

    Highcharts.chart("chart-balance-container", {
        chart: {
            spacingRight: 25,
        },
        title: {
            text: chartData.chart_title,
        },
        legend: {
            enabled: true,
        },
        xAxis: {
            min: 0.49,
            max: chartData.categories.length - 1.49,
            categories: chartData.categories,
            type: "category",
            tickmarkPlacement: "on",
        },
        yAxis: {
            labels: {
                formatter: function () {
                    if (this.value >= 100) {
                        return Highcharts.numberFormat(this.value / 1000, 1) + "k";
                    }
                    return Highcharts.numberFormat(this.value, 0);
                },
            },
            title: {
                text: ""
            },
        },
        tooltip: {
            split: true,
            pointFormat: "{series.name}: <b>{point.y:,.0f}€</b><br>",
        },
        plotOptions: {
            area: {
                fillOpacity: 0.6,
                marker: {
                    symbol: "circle",
                    fillColor: '#FFFFFF',
                    lineWidth: 2,
                    lineColor: null // inherit from series
                }
            }
        },
        series: [{
            name: chartData.incomes_title,
            data: chartData.incomes,
            color: "var(--chart-positive-dark)",
            type: "area",

        }, {
            name: chartData.expenses_title,
            data: chartData.expenses,
            color: "var(--chart-negative-dark)",
            type: "area"
        }]
    });
}
