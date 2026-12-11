// Planas' Last year chart (bookkeeping/CONTEXT.md) on `chart_paper.js`, its rows the
// Plan chart's sizes, so the two charts beside each other line up row by row

// two bars a row, parted by a hair; the whole month's diamond on the row's middle
var LAST_YEAR_BAR_PX = 13;
var LAST_YEAR_MARK_RADIUS_PX = 4;

// A bar's figure the row's diamond would cover moves past the diamond
function clearLastYearMarks() {
    const axis = this.yAxis[0];
    const mark = this.get("whole-month");
    if (!mark) {
        return;
    }
    const reach = LAST_YEAR_MARK_RADIUS_PX + PAPER_LABEL_GAP_PX;
    mark.points.forEach((markPoint) => {
        const at = axis.toPixels(markPoint.y, true);
        this.series.filter((series) => series !== mark).forEach((series) => {
            const label = series.points[markPoint.x].dataLabel;
            if (!label) {
                return;
            }
            const start = label.x;
            if (start - reach < at && at < start + label.getBBox().width + reach) {
                label.attr({ x: at + reach });
            }
        });
    });
}

// A tooltip's line: a name and its whole euros
function lastYearTipLine(name, euros) {
    return `${name}: <b>${paperEuros(euros)}</b><br>`;
}

// cents to euros, each a figure past its bar but none on a 0
function lastYearBars(cents, name, marks, figureColour) {
    return {
        name: name,
        data: cents.map((y) => y / 100),
        ...marks,
        borderWidth: 1,
        dataLabels: {
            enabled: true,
            crop: false,
            overflow: "allow",
            color: figureColour,
            formatter() { return this.y ? paperWhole(this.y) : ""; },
        },
    };
}

function drawLastYearChart() {
    const chartData = JSON.parse(document.getElementById("chart-last-year-data").textContent);
    const whole = chartData.lastYearWhole.map((y) => y / 100);
    const lastYear = lastYearBars(
        chartData.lastYear, chartData.lastYearTitle, PAPER_MARK_COLOURS.lastYear, "var(--skin-ink-muted)",
    );
    // the mark is no point of the tooltip's: last year's bar names it, where it is drawn
    lastYear.tooltip = {
        pointFormatter() {
            const line = lastYearTipLine(this.series.name, this.y);
            if (!whole[this.index]) {
                return line;
            }
            return line + lastYearTipLine(chartData.wholeMonthTitle, whole[this.index]);
        },
    };

    const series = [lastYear];
    if (chartData.thisYear.length) {
        // the reading in ink, beside last year's muted figure
        series.unshift(lastYearBars(
            chartData.thisYear, chartData.thisYearTitle, PAPER_MARK_COLOURS.thisYear, "var(--skin-ink)",
        ));
    }
    if (whole.length) {
        series.push({
            id: "whole-month",
            type: "scatter",
            name: chartData.wholeMonthTitle,
            // a whole month of 0 has no mark
            data: whole.flatMap((y, x) => (y ? [{ x: x, y: y }] : [])),
            marker: {
                symbol: "diamond",
                radius: LAST_YEAR_MARK_RADIUS_PX,
                fillColor: PAPER_MARK_COLOURS.lastYear.borderColor,
                lineWidth: 0,
            },
            // the theme's 2px series line would join the marks
            lineWidth: 0,
            enableMouseTracking: false,
        });
    }

    Highcharts.chart("chart-last-year-container", {
        chart: {
            type: "column",
            inverted: true,
            height: PLAN_ROW_PX * chartData.categories.length + PLAN_AXIS_PX,
            marginRight: PLAN_LABEL_ROOM_PX,
            events: { render: clearLastYearMarks },
        },
        legend: { enabled: false },
        xAxis: paperCategoryAxis(chartData.categories),
        yAxis: paperMoneyAxis(),
        tooltip: {
            shared: true,
            headerFormat: "<b>{point.key}</b><br>",
            pointFormatter() { return lastYearTipLine(this.series.name, this.y); },
        },
        plotOptions: {
            column: { pointWidth: LAST_YEAR_BAR_PX, groupPadding: 0.18, pointPadding: 0.02 },
        },
        series: series,
    });
}
