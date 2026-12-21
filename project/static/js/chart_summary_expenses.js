// The Summary's Išlaidos: a Small chart per chosen item, every one on the y top the
// service gives, so their heights compare.

// one bottom margin for every Small chart, so the zero lines in a row sit level
var SMALL_CHART_MARGIN_BOTTOM = 30;

// the room a year's label takes on the x axis
var SMALL_CHART_YEAR_PX = 40;

// on the Tab's load and each swap of its results; a notice in their place has no data
function drawSummaryExpenses() {
    paperDropDetachedCharts();
    const data = document.getElementById("chart-small-data");
    if (!data) {
        return;
    }
    const charts = JSON.parse(data.textContent);
    charts.charts.forEach((chart) => drawSmallChart(chart, charts));
}

function drawSmallChart(chart, charts) {
    document.getElementById(`chart-small-${chart.id}-total`).textContent =
        paperMoney(summaryEuros(chart.total));
    // read off the box before the draw: Highcharts measures every label it makes, and
    // 14 charts of 23 years made and dropped theirs for 5 s
    const container = `chart-small-${chart.id}-container`;
    const room = document.getElementById(container).clientWidth / charts.years.length;

    const drawn = Highcharts.chart(container, {
        chart: {
            type: "column",
            height: PAPER_CHART_HEIGHT.small,
            marginBottom: SMALL_CHART_MARGIN_BOTTOM,
            events: { render: paperFixEdgesAndDropCrowdedLabels },
        },
        legend: { enabled: false },
        xAxis: Highcharts.merge(paperCategoryAxis(charts.years), {
            tickPositioner: smallChartYears,
            labels: { autoRotation: false, style: { textOverflow: "none" } },
        }),
        yAxis: Highcharts.merge(paperMoneyAxis(), {
            min: 0,
            max: summaryEuros(charts.y_max),
            // a tick each 60 px of a short plot: at the theme's 120 the top tick
            // doubled a 5,6k top to 10k
            tickPixelInterval: 60,
            plotLines: [paperZeroRule()],
        }),
        tooltip: {
            formatter() {
                return `<b>${this.key}</b><br><b>${paperEuros(this.y)}</b>`;
            },
        },
        series: [
            {
                data: chart.series.map((cents, at) => ({
                    y: summaryEuros(cents),
                    spent: chart.spent[at],
                })),
                ...PAPER_MARK_COLOURS.data,
                borderWidth: 1,
                maxPointWidth: PAPER_MAX_POINT_WIDTH,
                dataLabels: {
                    enabled: room >= PAPER_LABEL_ROOM_PX,
                    crop: false,
                    overflow: "allow",
                    // a year with nothing spent prints no figure
                    filter: { property: "spent", operator: "==", value: true },
                    formatter() {
                        return paperMoney(this.y);
                    },
                },
            },
        ],
    });
    paperLabelsFollowRoom(drawn);
}

// A year labelled every few as the plot's width allows, counted back from the newest,
// so the running year keeps its label; on each render, so a resize steps again.
function smallChartYears() {
    const last = this.categories.length - 1;
    const step = Math.ceil((SMALL_CHART_YEAR_PX * this.categories.length) / this.len);
    const years = [];
    for (let at = last; at >= 0; at -= step) {
        years.unshift(at);
    }
    return years;
}
