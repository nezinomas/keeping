// each axis wears its series' colour, so a reader sees which scale is whose
var DRINKS_PROFILE_COLOURS = {
    rate: "var(--skin-data)",
    // a second measure rather than a second span, so ink; not harm, as an Intensity is
    // only read against a threshold
    intensity: "var(--skin-ink)",
    intensityPooled: "var(--skin-ink-faint)",
};

// A recurring-shape profile: how often a Drink was recorded, and how much on those days.
// Layers arrive back to front, so the selected year draws over the pooled range.
function chartDrinksProfile(idData, idContainer) {
    const chartData = JSON.parse(document.getElementById(idData).textContent);

    Highcharts.chart(idContainer, {
        chart: {
            // aligned ticks would override the rate axis' tickInterval, and only
            // the rate axis draws gridlines
            alignTicks: false,
            events: { render: paperLegendEdges },
        },
        legend: {
            // position comes from chart_paper.js
            enabled: true,
        },
        xAxis: {
            categories: chartData.categories,
            type: "category",
            crosshair: true,
        },
        yAxis: [
            drinksProfileRateAxis(chartData),
            drinksProfileIntensityAxis(chartData),
        ],
        tooltip: {
            shared: true,
            formatter: drinksProfileTooltip,
        },
        plotOptions: {
            column: {
                borderWidth: 1,
                groupPadding: 0.1,
                // the two spans are the same months, so they share one slot rather
                // than read as neighbours compared
                grouping: false,
            }
        },
        series: drinksProfileSeries(chartData),
    });
}

function drinksProfileRateAxis(chartData) {
    return {
        // ends at the rate this reader reaches, not a fixed cap: how often a
        // Drink is recorded differs by an order of magnitude between accounts
        title: {
            text: chartData.text.share_unit,
            style: { color: DRINKS_PROFILE_COLOURS.rate },
        },
        labels: {
            style: { color: DRINKS_PROFILE_COLOURS.rate },
        },
        // a share read off a floating baseline is not a share
        min: 0,
        ceiling: 100,
        tickInterval: 10,
        // padding would push a 29% peak onto the tick after the one it needs
        maxPadding: 0,
    };
}

function drinksProfileIntensityAxis(chartData) {
    return {
        // Std Av, not the dropdown's unit: the rule below is defined in Std Av
        title: {
            text: chartData.text.intensity_unit,
            style: { color: DRINKS_PROFILE_COLOURS.intensity },
        },
        labels: {
            style: { color: DRINKS_PROFILE_COLOURS.intensity },
        },
        min: 0,
        softMax: drinksRuleSoftMax(chartData.heavy_threshold),
        opposite: true,
        gridLineWidth: 0,
        plotLines: [drinksProfileHeavyRule(chartData)],
    };
}

function drinksProfileHeavyRule(chartData) {
    // the stat card above prints the whole sentence; a phone's chart fits only the level
    const level = `> ${chartData.heavy_threshold.toFixed(0)} ${chartData.text.intensity_unit}`;

    return {
        // muted ink, not harm: a level rather than a verdict. The chart's one dash, as
        // the Intensity's lines are ink too
        color: "var(--skin-ink-muted)",
        width: 1.5,
        dashStyle: "Dash",
        value: chartData.heavy_threshold,
        zIndex: 5,
        label: paperRuleLabel(paperRuleText(chartData.text.threshold_label, level)),
    };
}

// Each layer's column and line, the back layer's first.
function drinksProfileSeries(chartData) {
    const layerCount = chartData.layers.length;

    return chartData.layers.flatMap((layer, index) => {
        const place = {
            // the last layer is the reading the chart is about
            front: index === layerCount - 1,
            layerCount: layerCount,
            // the legend reads front layer first, whatever order they draw in
            legendIndex: layerCount - 1 - index,
        };
        return [
            drinksProfileRateSeries(layer, place, chartData.text),
            drinksProfileIntensitySeries(layer, place, chartData.text),
        ];
    });
}

// A single layer needs no span: the tab already names its year.
function drinksProfileSeriesName(metric, layer) {
    return layer.label ? `${metric} · ${layer.label}` : metric;
}

function drinksProfileRateSeries(layer, place, text) {
    const paired = place.layerCount > 1;

    // two layers share one slot (`grouping` above): the back one full width,
    // the front one narrowed inside it
    let pointPadding = 0.1;
    if (paired) {
        pointPadding = place.front ? 0.18 : 0;
    }

    // the compared span behind is the light tint, this span in front the heavy
    // one; a lone layer is a one-series chart and stays light (Q21.2, O21.6)
    const marks = place.front && paired
        ? PAPER_MARK_COLOURS.heavy
        : PAPER_MARK_COLOURS.data;

    return {
        type: "column",
        name: drinksProfileSeriesName(text.share, layer),
        data: layer.drinking_day_share,
        yAxis: 0,
        // a tint inside an edge, so a solid block does not compete with the line
        ...marks,
        pointPadding: pointPadding,
        zIndex: 1,
        legendIndex: place.legendIndex,
        // the tooltip groups by span, so it needs the metric apart from `name`
        metric: text.share,
        unit: text.share_unit,
        layerLabel: layer.label,
        // the axis colour: a tint fill is too pale as a bullet
        dotColor: DRINKS_PROFILE_COLOURS.rate,
        valueClass: "chart-tip--data",
    };
}

function drinksProfileIntensitySeries(layer, place, text) {
    const colour = place.front
        ? DRINKS_PROFILE_COLOURS.intensity
        : DRINKS_PROFILE_COLOURS.intensityPooled;

    return {
        type: "line",
        name: drinksProfileSeriesName(text.intensity, layer),
        data: layer.intensity,
        yAxis: 1,
        color: colour,
        // both solid: a dash would read as the Heavy day rule
        lineWidth: place.front ? PAPER_LINE_WIDTH : 1.5,
        // above every column, or a backdrop's columns would bury it
        zIndex: 3,
        marker: {
            enabled: place.front,
            radius: 4,
            symbol: "circle",
        },
        // after every layer's column
        legendIndex: place.layerCount + place.legendIndex,
        metric: text.intensity,
        unit: text.intensity_unit,
        layerLabel: layer.label,
        dotColor: colour,
    };
}

// The tooltip's `formatter`, one block per span: a span's column and line are two
// readings of it.
function drinksProfileTooltip() {
    if (!this.points || !this.points.length) {
        return false;
    }

    // `points` arrives back to front; the front reading goes first, as in the legend
    const blocks = drinksProfilePointsByLayer(this.points)
        .reverse()
        .map(drinksProfileTooltipBlock);
    return this.points[0].key + blocks.join("");
}

function drinksProfilePointsByLayer(points) {
    const groups = [];
    points.forEach(function (point) {
        const label = point.series.userOptions.layerLabel;
        let group = groups.find((candidate) => candidate.label === label);
        if (!group) {
            group = { label: label, points: [] };
            groups.push(group);
        }
        group.points.push(point);
    });
    return groups;
}

function drinksProfileTooltipBlock(group) {
    // a single layer needs no heading: the tab names its span
    const heading = group.label ? `<br/><b>${group.label}</b>` : "";
    const lines = group.points.map(function (point) {
        const options = point.series.userOptions;
        // -1: the decimals the figure has
        const figure = Highcharts.numberFormat(point.y, -1);
        // a line's figure names no class: it is the tooltip's own ink
        const valueClass = options.valueClass ? ` class="${options.valueClass}"` : "";
        return `<br/><span style="color: ${options.dotColor}">●</span> `
            + `${options.metric}: <span${valueClass}>`
            + `<b>${figure} ${options.unit}</b></span>`;
    });
    return heading + lines.join("");
}
