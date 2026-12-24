function chartDrinksHeavyDays(idData, idContainer) {
    const chartData = JSON.parse(document.getElementById(idData).textContent);

    Highcharts.chart(idContainer, {
        chart: Highcharts.merge(PAPER_PANE_TITLE_SPACE, {
            type: "column",
            events: { render: drinksClearRuleLabels },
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
            softMax: drinksRuleSoftMax(chartData.high_risk),
            allowDecimals: false,
            plotLines: drinksRiskRules(
                chartData,
                (name, value) => paperRuleText(name, value.toFixed(0))
            ),
        },
        tooltip: {
            pointFormat: '{series.name}: <span class="{point.tipClass}"><b>{point.y}</b></span><br/>'
        },
        series: [{
            name: chartData.text.heavy,
            data: drinksRiskBars(chartData),
            borderWidth: 1,
        }]
    });
};
