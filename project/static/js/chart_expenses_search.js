// A search's sums, a column per year or month, ruled at their average. No
// `paperFixEdges`: twelve columns overflowed a mockup's stack, the cause not found.
function chartExpensesSearch(idData, idContainer) {
    const chartData = JSON.parse(
        document.getElementById(idData).textContent
    );
    const text = chartData.text;
    const marks = PAPER_MARK_COLOURS.data;
    // a bar not read whole yet (a year from today's on, a month after today) is faded
    const faded = paperFadedMarks(marks);
    const data = chartData.data.map(function (value, index) {
        return chartData.unfinished[index] && value !== null
            ? { y: value, ...faded }
            : value;
    });
    const rules = "average" in chartData ? [{
        value: chartData.average,
        color: "var(--skin-ink)",
        dashStyle: "Dot",
        width: PAPER_LINE_WIDTH,
        zIndex: 4,
        label: paperRuleLabel(
            paperRuleText(text.average, paperEuros(chartData.average))
        ),
    }] : [];

    Highcharts.chart(idContainer, {
        chart: {
            type: "column",
        },
        xAxis: {
            categories: chartData.categories,
            // below 768 the names tilt: level, two months' names touched at 360
            labels: PAPER_WIDE ? {} : { rotation: -45 },
        },
        yAxis: Object.assign(paperMoneyAxis(), { plotLines: rules }),
        tooltip: {
            formatter() {
                const unfinished = chartData.unfinished[this.point.index]
                    ? `<br>${text.unfinished}`
                    : "";
                return `<b>${this.key}</b><br>${text.sum}: <b>${paperEuros(this.y)}</b>${unfinished}`;
            },
        },
        series: [{
            name: text.sum,
            ...marks,
            borderWidth: 1,
            maxPointWidth: PAPER_MAX_POINT_WIDTH,
            data: data,
            dataLabels: {
                enabled: PAPER_WIDE,
                formatter: paperFigure(0),
            },
        }],
    });
}
