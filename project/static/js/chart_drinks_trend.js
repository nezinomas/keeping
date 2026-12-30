function chartTrend(idData, idContainer) {
    const chartData = JSON.parse(document.getElementById(idData).textContent);

    Highcharts.chart(idContainer, {
        chart: {
            alignTicks: false,
            events: { render: paperLegendEdges },
        },
        legend: {
            enabled: true,
        },
        xAxis: {
            categories: chartData.categories,
            type: "category",
            tickInterval: Math.ceil(chartData.categories.length / 12),
            labels: {
                rotation: -45,
                formatter: function () {
                    return this.value.slice(5);
                }
            }
        },
        yAxis: [drinksTrendRollingAxis(chartData), drinksTrendDailyAxis(chartData)],
        tooltip: {
            shared: true,
            pointFormat: drinksTrendTooltipLine(chartData, "<span style='color: {series.color}'>"),
        },
        series: drinksTrendSeries(chartData),
    });
}

// The axis the rolling averages and the Limit are read on.
function drinksTrendRollingAxis(chartData) {
    const limit = chartData.limit;

    return {
        title: {
            text: chartData.text.unit
        },
        min: 0,
        endOnTick: false,
        maxPadding: 0.02,
        tickPixelInterval: 35,
        // the axis passes the Limit, however low the averages: a tenth over it is room
        // for the rule's label
        ...(limit.is_set && {
            softMax: limit.amount * 1.1,
            plotLines: [drinksTrendLimitRule(chartData)],
        }),
    };
}

function drinksTrendDailyAxis(chartData) {
    return {
        title: {
            text: `${chartData.text.daily}, ${chartData.text.unit}`,
        },
        min: 0,
        endOnTick: false,
        opposite: true,
        gridLineWidth: 0,
    };
}

function drinksTrendLimitRule(chartData) {
    const limit = chartData.limit;

    return {
        color: "var(--skin-harm)",
        width: 1.5,
        dashStyle: "Dash",
        value: limit.amount,
        zIndex: 10,
        label: paperRuleLabel(
            `${chartData.text.limit}: ${Highcharts.numberFormat(limit.amount, chartData.decimals)}`,
            "harm"
        )
    };
}

// A series' tooltip line, a Highcharts format, in the span `opening` starts.
function drinksTrendTooltipLine(chartData, opening) {
    return `${opening}{series.name}: <b>{point.y:,.${chartData.decimals}f} ${chartData.text.unit}</b></span><br/>`;
}

function drinksTrendSeries(chartData) {
    const rolling = { type: "spline", marker: { enabled: false } };

    return [
        {
            type: "column",
            name: chartData.text.daily,
            data: chartData.daily,
            yAxis: 1,
            color: "var(--skin-hair)",
            opacity: 1,
            legendIndex: 2,
            borderWidth: 0,
            groupPadding: 0.05,
            pointPadding: 0,
            crisp: false,
            tooltip: {
                pointFormat: drinksTrendTooltipLine(chartData, '<span class="chart-tip--muted">'),
            }
        },
        {
            ...rolling,
            name: chartData.text.r30,
            data: chartData.rolling_30,
            color: "var(--skin-data)",
            legendIndex: 0,
            lineWidth: 2.5,
        },
        {
            ...rolling,
            name: chartData.text.r7,
            data: chartData.rolling_7,
            color: "var(--skin-year-0)",
            legendIndex: 1,
            visible: false,
            lineWidth: 1.5,
        },
    ];
}
