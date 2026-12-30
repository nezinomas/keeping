function chartDrinksWeekly(idData, idContainer) {
    const chartData = JSON.parse(document.getElementById(idData).textContent);

    Highcharts.chart(idContainer, {
        chart: {
            type: "column",
            events: { render: drinksClearRuleLabels },
        },
        legend: {
            enabled: false,
        },
        xAxis: {
            categories: chartData.categories,
            type: "category",
            tickInterval: Math.ceil(chartData.categories.length / 12),
            labels: {
                rotation: -45,
                formatter: function () {
                    // categories are full ISO dates of each week's start
                    return this.value.slice(5);
                }
            }
        },
        yAxis: {
            title: {
                text: chartData.text.unit
            },
            min: 0,
            softMax: drinksRuleSoftMax(chartData.high_risk),
            // a week inside the guideline is no achievement to shade. Above it one
            // tint: the two rules and the bars' colours tell guideline from threshold
            plotBands: [
                { from: chartData.low_risk, to: Number.MAX_VALUE, color: "var(--skin-harm-tint)" }
            ],
            plotLines: drinksRiskRules(
                chartData,
                (name, value) => `${name}: ${Highcharts.numberFormat(value, 1)}`
            ),
        },
        tooltip: {
            useHTML: true,
            formatter: function () {
                const end = chartData.week_ends[this.point.index];
                // the week's band as a text class (`tipClass`): the bars' fills and
                // edges are mark colours and fail AA as text
                return `<span class="tooltip-header">${this.point.category} &ndash; ${end}</span><br/>`
                    + `${this.series.name}: <span class="${this.point.options.tipClass}">`
                    + `<b>${Highcharts.numberFormat(this.y, 1)} Std Av</b></span>`;
            }
        },
        series: [{
            name: chartData.text.weekly,
            data: drinksRiskBars(chartData),
            borderWidth: 1,
        }]
    });
};
