// Planas' Free money chart on `chart_paper.js`: the month's free money left day by day;
// the service decides which lines a month draws and today (bookkeeping/CONTEXT.md)

// A line's cents as [day, euros] points, its first on day 1
function freeMoneyLine(cents) {
    return cents.map((y, index) => [index + 1, y / 100]);
}

// A figure on its point, drawn past the plot when it must be
function freeMoneyFigure(align, verticalAlign, x, y) {
    return {
        enabled: true,
        crop: false,
        overflow: "allow",
        align: align,
        verticalAlign: verticalAlign,
        x: x,
        y: y,
        formatter() { return paperEuros(this.y); },
    };
}

// Today's fact above its point, left of it; on the month's first two days right of
// it, clear of the value axis
function freeMoneyTodayFigure(day) {
    return day <= 2
        ? freeMoneyFigure("left", "bottom", PAPER_LABEL_GAP_PX, -PAPER_LABEL_GAP_PX)
        : freeMoneyFigure("right", "bottom", -PAPER_LABEL_GAP_PX, -PAPER_LABEL_GAP_PX);
}

// The projected end right of its point, centred on it, in the margin the chart keeps
// past the month's last day, where no line reaches
function freeMoneyEndFigure() {
    return freeMoneyFigure("left", "middle", PAPER_LABEL_GAP_PX, 0);
}

// A line's points, the one on `figureAt` carrying `figure`
function freeMoneyPoints(line, figureAt, figure) {
    return line.map(([x, y]) => (
        x === figureAt ? { x: x, y: y, dataLabels: figure } : [x, y]
    ));
}

// The right margin that holds the projected end's figure, once it is drawn;
// unanimated, so the plot does not slide into its new margin after the first paint
function freeMoneyKeepEndFigure(chart) {
    const projection = chart.get("projection");
    if (projection) {
        const end = projection.points.at(-1).dataLabel;
        chart.update(
            { chart: { marginRight: PAPER_LABEL_GAP_PX + end.width + chart.spacing[1] } },
            true,
            false,
            false
        );
    }
}

// Room above today's fact for its figure under the today chip: a month spent short of
// its plan draws today's fact at the top, so the axis' top rises to clear the figure
function freeMoneyKeepTodayFigure(chart) {
    const rule = chart.xAxis[0].plotLinesAndBands[0];
    if (!rule) {
        return;
    }
    const fact = chart.series[0].points.find((point) => point.dataLabel);
    const chip = rule.label.element.getBoundingClientRect();
    const room = chip.bottom + PAPER_LABEL_GAP_PX
        - fact.dataLabel.element.getBoundingClientRect().top;
    if (room > 0) {
        // the axis' top that draws today's fact `room` px lower
        const axis = chart.yAxis[0];
        const share = (fact.plotY + room) / chart.plotHeight;
        axis.setExtremes(axis.min, (fact.y - share * axis.min) / (1 - share), true, false);
    }
}

// The fact line's points; in today's month, the one on today carries its figure
function freeMoneyFactPoints(chartData) {
    const fact = freeMoneyLine(chartData.fact);
    if (chartData.state !== "today") {
        return fact;
    }
    const today = chartData.today;
    return freeMoneyPoints(fact, today, freeMoneyTodayFigure(today));
}

// Today's rule, in today's month alone; its chip faces the month's middle, so it
// stays in the chart
function freeMoneyTodayRules(chartData, days) {
    if (chartData.state !== "today") {
        return [];
    }
    return [{
        value: chartData.today,
        color: "var(--skin-hair)",
        width: 1,
        zIndex: 3,
        label: paperDayRuleLabel(chartData.todayTitle, chartData.today > days / 2),
    }];
}

function drawFreeMoneyChart() {
    const chartData = JSON.parse(
        document.getElementById("chart-free-money-data").textContent
    );
    const days = chartData.plan.length;
    const projection = chartData.projection.map((point) => [point.x, point.y / 100]);

    // the tooltip names the fact first, as the series' order; the fact and its
    // projection painted over the plan (zIndex)
    const series = [{
        name: chartData.factTitle,
        data: freeMoneyFactPoints(chartData),
        color: "var(--skin-data)",
        zIndex: 1,
    }, {
        name: chartData.planTitle,
        data: freeMoneyLine(chartData.plan),
        color: "var(--skin-ink-faint)",
        lineWidth: PAPER_LINE_WIDTH / 2,
    }];
    if (projection.length) {
        series.push({
            id: "projection",
            data: freeMoneyPoints(projection, days, freeMoneyEndFigure()),
            color: "var(--skin-data)",
            dashStyle: "Dash",
            zIndex: 1,
            enableMouseTracking: false,
        });
    }

    Highcharts.chart("chart-free-money-container", {
        chart: {
            events: {
                load() {
                    freeMoneyKeepEndFigure(this);
                    freeMoneyKeepTodayFigure(this);
                },
            },
        },
        legend: { enabled: false },
        plotOptions: {
            series: { marker: { enabled: false } },
        },
        xAxis: {
            min: 1,
            max: days,
            tickInterval: 1,
            // a phone labels every third day in every month: today's plot, narrowed by
            // the end figure's margin, holds no more
            labels: { step: PAPER_WIDE ? 1 : 3 },
            plotLines: freeMoneyTodayRules(chartData, days),
        },
        yAxis: Highcharts.merge(paperMoneyAxis(), {
            // 0 stays on the axis, so its rule is drawn in a month that never nears it
            softMin: 0,
            softMax: 0,
            plotBands: [{
                from: -Number.MAX_VALUE,
                to: 0,
                color: "var(--skin-harm-tint)",
            }],
            plotLines: [paperZeroRule()],
        }),
        tooltip: {
            shared: true,
            headerFormat: "<b>{point.key}</b><br>",
            pointFormatter() {
                return `${this.series.name}: <b>${paperEuros(this.y)}</b><br>`;
            },
        },
        series: series,
    });
}
