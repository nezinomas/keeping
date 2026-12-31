// one decimal when there is a fraction, none for a whole figure; rounded to a
// millionth first, as on the Cards: float noise is no fraction
function countFigure(value) {
    const figure = Number(value.toFixed(6));
    return Highcharts.numberFormat(figure, Number.isInteger(figure) ? 0 : 1, undefined, "");
}

// `chart_paper.js` supplies the ground, the faces, the axes and the gridlines.
function chartPeriodicity(idData, idContainer, marginBottom) {
    const chartData = JSON.parse(
        document.getElementById(idData).textContent
    );

    if (!chartData.categories.length) {
        chartData.categories = ["0"];
        chartData.data = [0];
    }

    Highcharts.chart(idContainer, {
        chart: {
            type: "column",
            marginBottom: marginBottom,
        },
        legend: {
            enabled: false,
        },
        xAxis: {
            categories: chartData.categories,
            type: "category",
        },
        yAxis: {
            title: {
                text: ""
            },
            min: 0,
            allowDecimals: false,
        },
        tooltip: {
            headerFormat: "",
            pointFormatter: function () {
                return `${this.category}: <b>${countFigure(this.y)}</b><br>`;
            },
        },
        series: [{
            data: chartData.data,
            // a one-series chart's light tint (sass.md *Default chart colours*)
            ...PAPER_MARK_COLOURS.data,
            borderWidth: 1,
            dataLabels: {
                enabled: true,
                // an empty category has no bar to hang a figure on
                formatter: function () {
                    return this.y !== 0 ? countFigure(this.y) : "";
                },
            }
        }]
    });
}
