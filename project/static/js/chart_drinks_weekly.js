function chartDrinksWeekly(idData, idContainer) {
    const chartData = JSON.parse(document.getElementById(idData).textContent);

    Highcharts.chart(idContainer, {
        chart: {
            type: "column",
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
            // a week inside the guideline is no achievement to shade. Above it one
            // tint: the two rules and the bars' colours tell guideline from threshold
            plotBands: [
                { from: chartData.low_risk, to: Number.MAX_VALUE, color: "var(--skin-harm-tint)" }
            ],
            plotLines: [
                {
                    color: "var(--skin-harm-soft)",
                    width: 1.5,
                    dashStyle: "Dash",
                    value: chartData.low_risk,
                    zIndex: 5,
                    // the rule keeps the soft harm step; its label does not,
                    // because that step is a mark colour and fails AA as text
                    label: paperRuleLabel(
                        `${chartData.text.guideline}: ${chartData.low_risk.toFixed(1)}`
                    )
                },
                {
                    color: "var(--skin-harm)",
                    width: 1.5,
                    dashStyle: "Dash",
                    value: chartData.high_risk,
                    zIndex: 5,
                    label: paperRuleLabel(
                        `${chartData.text.high_risk_guideline}: ${chartData.high_risk.toFixed(1)}`,
                        "harm"
                    )
                }
            ]
        },
        tooltip: {
            useHTML: true,
            formatter: function () {
                const end = chartData.week_ends[this.point.index];
                // the week's band in a text colour (`tipColor`): the bars' fills and
                // edges are mark colours and fail AA as text
                return `<span class="tooltip-header">${this.point.category} &ndash; ${end}</span><br/>`
                    + `${this.series.name}: <span style="color: ${this.point.options.tipColor}">`
                    + `<b>${Highcharts.numberFormat(this.y, 1)} Std Av</b></span>`;
            }
        },
        series: [{
            name: chartData.text.weekly,
            // a week inside the Low-risk guideline has crossed nothing and is the
            // plain reading; past it the near step, past High-risk the harm pair
            data: chartData.data.map(function (stdav) {
                if (stdav === null) {
                    return null;
                }

                let marks = PAPER_MARK_COLOURS.data;
                let tipColor = "var(--skin-data)";
                if (stdav > chartData.high_risk) {
                    marks = PAPER_MARK_COLOURS.harm;
                    tipColor = "var(--skin-harm)";
                } else if (stdav > chartData.low_risk) {
                    marks = PAPER_MARK_COLOURS.near;
                    // ink, as the Low-risk rule's label: the near step fails AA as
                    // text, and harm text is the High-risk step's alone
                    tipColor = "var(--skin-ink)";
                }

                return { y: stdav, ...marks, tipColor: tipColor };
            }),
            borderWidth: 1,
        }]
    });
};
