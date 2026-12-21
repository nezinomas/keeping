function chartDrinksHeavyDays(idData, idContainer) {
    const chartData = JSON.parse(document.getElementById(idData).textContent);

    // a month up to Low-risk is the plain reading, past it the near step, past
    // High-risk the harm pair (Q21.8); its tooltip figure classed as Weekly's
    const data = chartData.data.map((y) => {
        if (y > chartData.high_risk) {
            return { y: y, ...PAPER_MARK_COLOURS.harm, tipClass: "chart-tip--harm" };
        }
        if (y > chartData.low_risk) {
            return { y: y, ...PAPER_MARK_COLOURS.near, tipClass: "" };
        }
        return { y: y, ...PAPER_MARK_COLOURS.data, tipClass: "chart-tip--data" };
    });

    Highcharts.chart(idContainer, {
        chart: Highcharts.merge(PAPER_PANE_TITLE_SPACE, {
            type: "column",
        }),
        legend: {
            enabled: false,
        },
        xAxis: {
            categories: chartData.categories,
            type: "category",
        },
        yAxis: {
            title: Highcharts.merge(PAPER_PANE_TITLE, {
                text: chartData.text.definition,
            }),
            min: 0,
            allowDecimals: false,
            plotLines: [
                {
                    color: "var(--skin-harm-soft)",
                    width: 1.5,
                    dashStyle: "Dash",
                    value: chartData.low_risk,
                    zIndex: 5,
                    // the soft harm step is a mark colour and fails AA as text
                    label: paperRuleLabel(
                        paperRuleText(
                            chartData.text.guideline,
                            chartData.low_risk.toFixed(0)
                        )
                    )
                },
                {
                    color: "var(--skin-harm)",
                    width: 1.5,
                    dashStyle: "Dash",
                    value: chartData.high_risk,
                    zIndex: 5,
                    label: paperRuleLabel(
                        paperRuleText(
                            chartData.text.high_risk_guideline,
                            chartData.high_risk.toFixed(0)
                        ),
                        "harm"
                    )
                }
            ]
        },
        tooltip: {
            pointFormat: '{series.name}: <span class="{point.tipClass}"><b>{point.y}</b></span><br/>'
        },
        series: [{
            name: chartData.text.heavy,
            data: data,
            borderWidth: 1,
        }]
    });
};
