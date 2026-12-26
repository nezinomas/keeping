// The paper skin's chart half, loaded only by pages wearing `.paper-skin`.
// Colours are `--skin-*` tokens; `var()` resolves in Highcharts' inline SVG styles.

// A chart's small text: every axis label and title, figure on a mark and rule label.
// `var`, because a re-run page script would throw on a redeclared `const`.
var PAPER_CHART_TEXT_PX = 12;
var PAPER_CHART_TEXT = {
    fontFamily: "var(--skin-display)",
    fontSize: `${PAPER_CHART_TEXT_PX}px`,
};

// A rule's label, on the right, as the left corner holds the pane name. `state` names
// its chip's colour: "muted" a guide, "harm" a limit, a series' hue its average.
function paperRuleLabel(text, state = "muted") {
    return {
        useHTML: true,
        align: "right",
        x: -6,
        y: -13, // the chip clears its rule
        text: `<span class="chart-rule-label chart-rule-label--${state}">${text}</span>`,
    };
}

// A day rule's chip, upright at the plot's top: right of the rule, clear of the value
// axis' top label, or left of it when `leftOfRule`, clear of the plot's right edge.
function paperDayRuleLabel(text, leftOfRule, state = "muted") {
    return {
        ...paperRuleLabel(text, state),
        rotation: 0,
        verticalAlign: "top",
        align: leftOfRule ? "right" : "left",
        x: leftOfRule ? -2 : 2,
        y: 0,
    };
}

// The 1px ink rule a value axis draws at 0.
function paperZeroRule() {
    return { value: 0, color: "var(--skin-ink)", width: 1, zIndex: 3 };
}

// A figure's gap from the mark or point it reads.
var PAPER_LABEL_GAP_PX = 6;

// A series' line, and a rule drawn as its line: 2px reads as drawn, not printed heavy.
var PAPER_LINE_WIDTH = 2;

// The chart heights. Standard is the theme's; a chart with two panes asks for large; one
// of a grid of small charts, small.
var PAPER_CHART_HEIGHT = { standard: 350, large: 420, small: 200 };

// Read once, at the table headers' breakpoint: below it a chart's text is cut to fit.
var PAPER_WIDE = window.matchMedia("(min-width: 768px)").matches;

// A rule's text: its name and level on a wide chart, the level alone on a phone,
// where the whole text would spill past the plot's left edge.
function paperRuleText(name, level) {
    return PAPER_WIDE ? `${name}: ${level}` : String(level);
}

// Every figure printed on a mark: the theme's face, size and weight; its colour is
// the theme's `dataLabels.color`, as a `style.color` loses to it.
var PAPER_DATA_LABEL_STYLE = {
    ...PAPER_CHART_TEXT,
    fontWeight: "400",
    textOutline: "none",
};

// A figure on a mark, left off a mark of zero or below.
function paperFigure(decimals) {
    return function () {
        return this.y > 0 ? Highcharts.numberFormat(this.y, decimals) : "";
    };
}

// A category narrower than this cannot hold its figures apart (PH-4); the tooltip
// still names them.
var PAPER_LABEL_ROOM_PX = 30;

// On each render (load, resize, legend click): the first-printing series' figures off
// while a category is too narrow, on once roomy; only a change redraws, so it stops.
function paperDropCrowdedLabels() {
    const axis = this.xAxis[0];
    const roomy = axis.len / axis.categories.length >= PAPER_LABEL_ROOM_PX;
    this.paperLabelled = this.paperLabelled
        || this.series.filter((s) => s.options.dataLabels && s.options.dataLabels.enabled);
    const changing = this.paperLabelled.filter((s) => s.options.dataLabels.enabled !== roomy);
    if (!changing.length) {
        return;
    }
    changing.forEach((s) => s.update({ dataLabels: { enabled: roomy } }, false));
    this.redraw();
}

// A chart whose figures started off, its box guessed too narrow: from here each render
// sets them by the plot, as it would had they started on.
function paperLabelsFollowRoom(chart) {
    chart.paperLabelled = chart.series.filter((s) => s.options.dataLabels);
    paperDropCrowdedLabels.call(chart);
}

// A swap leaves the charts it took out in `Highcharts.charts`: each swap would keep
// one more set.
function paperDropDetachedCharts() {
    Highcharts.charts
        .filter((chart) => chart && !chart.renderTo.isConnected)
        .forEach((chart) => chart.destroy());
}

// The `render` event of a chart that prints figures: a chart takes one, and it replaces
// a two-pane base's own `paperFixEdges`, so it runs both.
function paperFixEdgesAndDropCrowdedLabels() {
    paperFixEdges.call(this);
    paperDropCrowdedLabels.call(this);
}

// On each render, a column's legend swatch inside its bars' edge: Highcharts paints the
// fill alone. A hidden series' edge greys with its fill.
function paperLegendEdges() {
    this.series.filter((s) => s.type === "column").forEach((series) => {
        const symbol = series.legendItem?.symbol;
        if (!symbol) {
            return;
        }
        symbol.attr({
            stroke: series.visible ? series.options.borderColor : symbol.attr("fill"),
            "stroke-width": series.options.borderWidth,
        });
    });
}

// The `render` event of a chart that prints figures and names its columns in a legend.
function paperFixEdgesLabelsAndLegend() {
    paperFixEdgesAndDropCrowdedLabels.call(this);
    paperLegendEdges.call(this);
}

// A mark's fill and edge by role (sass.md *Default chart colours*); `lastYear` and
// `thisYear` are readers' names for light and heavy, not colours of their own.
var PAPER_MARK_COLOURS = {
    data: { color: "var(--skin-data-tint)", borderColor: "var(--skin-year-0)" },
    heavy: { color: "var(--skin-data-heavy)", borderColor: "var(--skin-data)" },
    near: { color: "var(--skin-harm-pale)", borderColor: "var(--skin-harm-soft)" },
    harm: { color: "var(--skin-harm-soft)", borderColor: "var(--skin-harm)" },
};
PAPER_MARK_COLOURS.lastYear = PAPER_MARK_COLOURS.data;
PAPER_MARK_COLOURS.thisYear = PAPER_MARK_COLOURS.heavy;

// A figure in whole euros, as a chart's own reading prints it.
function paperWhole(value) {
    return Highcharts.numberFormat(value, 0);
}

// Whole euros, as a tooltip prints a sum.
function paperEuros(value) {
    return paperWhole(value) + "€";
}

// A share, one decimal and a bare "%" ("25,9%", Q36)
function paperPercent(value) {
    return Highcharts.numberFormat(value, 1) + "%";
}

// A sum's share of its total, both in euros: over whole cents and multiplied first, as
// a float otherwise falls a hair short of a half
function paperShare(sum, total) {
    return paperPercent(Math.round(sum * 100) * 100 / Math.round(total * 100));
}

// A money figure: from 100 either way in thousands ("0,1k", "-2,5k"), below it whole.
function paperMoney(value) {
    if (Math.abs(value) >= 100) {
        return Highcharts.numberFormat(value / 1000, 1) + "k";
    }
    return paperWhole(value);
}

// A money axis, its figures `paperMoney`'s.
function paperMoneyAxis() {
    return {
        title: { text: "" },
        labels: { formatter() { return paperMoney(this.value); } },
        tickPixelInterval: 120,
        tickPositioner: paperMoneyTicks,
    };
}

// Past 100 the step is of 100s: 250 would print "0,3k" and 50 print two ticks alike
// (Q358). Nothing returned keeps Highcharts' ticks; a list skips its tick-amount pass.
function paperMoneyTicks() {
    const reach = Math.max(Math.abs(this.min), Math.abs(this.max));
    if (reach < 100 || this.tickInterval % 100 === 0) {
        return undefined;
    }
    // a step under 100, or Highcharts' 250
    const step = this.tickInterval < 100 ? 100 : 500;
    const ticks = [];
    for (let tick = Math.floor(this.min / step) * step; tick < this.max + step; tick += step) {
        ticks.push(tick);
    }
    return ticks;
}

// Two charts side by side keep one bottom margin, room for a month axis' tilted names,
// so both plots end on one line.
var PAPER_PAIR_MARGIN_BOTTOM = 70;

// The widest a column grows, however few its categories.
var PAPER_MAX_POINT_WIDTH = 28;

// What a series not hovered fades to, and a mark drawn paler takes too.
var PAPER_INACTIVE_OPACITY = 0.35;

// A colour at the inactive opacity: a mark that is not the whole reading yet.
function paperFaded(colour) {
    return `color-mix(in srgb, ${colour} ${PAPER_INACTIVE_OPACITY * 100}%, transparent)`;
}

// A mark's fill and edge both faded: a mark that is not the whole reading yet.
function paperFadedMarks(colours) {
    return Object.fromEntries(
        Object.entries(colours).map(([key, colour]) => [key, paperFaded(colour)]),
    );
}

// A category axis for `paperFixEdges`, whose widened edges leave room for a tick past
// the last category: only a real category prints.
function paperCategoryAxis(categories) {
    return {
        categories: categories,
        type: "category",
        tickmarkPlacement: "on",
        labels: { formatter() { return categories[this.pos] ?? ""; } },
        // the default (five categories) stretched back what `paperFixEdges` asks under
        // seven, so it asked again each render; a 0 reads as unset, so the least above
        minRange: Number.MIN_VALUE,
    };
}

// The first and last category sit a fixed distance in from the plot edge, so a
// chart of 21 years and one of 12 months keep the same margins at any width.
var PAPER_EDGE_PX = 18;

function paperFixEdges() {
    const axis = this.xAxis[0];
    const last = axis.categories.length - 1;
    if (last < 1) {
        return;
    }

    // a category axis widens the range by half a category on each side itself
    const pad = PAPER_EDGE_PX * last / (axis.len - 2 * PAPER_EDGE_PX);
    const offset = axis.minPointOffset || 0;
    const min = offset - pad;
    const max = last + pad - offset;
    if (Math.abs(axis.min - min) > 1e-6 || Math.abs(axis.max - max) > 1e-6) {
        axis.setExtremes(min, max, true, false);
    }
}

// A y-axis title laid flat above the plot, where a rotated one would not fit. It rises
// this far; its chart's top margin holds the rise and the title's line above it.
var PAPER_PANE_TITLE_RISE = 18;
var PAPER_PANE_TITLE = {
    align: "high",
    rotation: 0,
    offset: 0,
    reserveSpace: false,
    textAlign: "left",
    x: 0,
    y: -PAPER_PANE_TITLE_RISE,
    style: { whiteSpace: "nowrap", textOverflow: "clip" },
};
var PAPER_PANE_TITLE_SPACE = { marginTop: PAPER_PANE_TITLE_RISE + PAPER_CHART_TEXT_PX };

// The parts of a two-pane chart: a reading on top, bars below. Pieces, not one
// config, because `Highcharts.merge` replaces arrays instead of merging them.
function paperTwoPanes() {
    const dataHue = "var(--skin-data)";
    // the bottom pane takes what the top pane and the gap between them leave
    const topHeight = 68;
    const gap = 12;

    return {
        dataHue: dataHue,
        base: {
            chart: Highcharts.merge(PAPER_PANE_TITLE_SPACE, {
                height: PAPER_CHART_HEIGHT.large,
                events: { render: paperFixEdges },
            }),
            legend: { enabled: false },
            tooltip: { shared: true },
        },
        xAxis: paperCategoryAxis,
        paneTop: {
            min: 0,
            top: "0%",
            height: `${topHeight}%`,
            title: PAPER_PANE_TITLE,
        },
        paneBottom: {
            min: 0,
            endOnTick: false,
            // headroom, so the tallest bar's label stays clear of the pane name
            maxPadding: 0.3,
            top: `${topHeight + gap}%`,
            height: `${100 - topHeight - gap}%`,
            offset: 0,
            labels: { style: { color: dataHue } },
            title: Highcharts.merge(PAPER_PANE_TITLE, { style: { color: dataHue } }),
        },
        bottomBars: {
            type: "column",
            yAxis: 1,
            ...PAPER_MARK_COLOURS.data,
            borderWidth: 1,
            grouping: false,
            maxPointWidth: PAPER_MAX_POINT_WIDTH,
            showInLegend: false,
            dataLabels: {
                enabled: true,
                crop: false,
                overflow: "allow",
                formatter: paperFigure(1),
            },
        },
    };
}

// `colors` is the ordinal ramp Year Comparison draws from — years are ordered,
// so they take steps of one hue, palest year first, rather than a hue each.
Highcharts.setOptions({
    colors: [
        "var(--skin-year-0)",
        "var(--skin-year-1)",
        "var(--skin-year-2)",
        "var(--skin-year-3)",
        "var(--skin-year-4)",
        "var(--skin-year-5)",
    ],
    chart: {
        backgroundColor: "none",
        height: PAPER_CHART_HEIGHT.standard,
        spacing: [12, 6, 10, 6],
        style: {
            fontFamily: PAPER_CHART_TEXT.fontFamily,
        },
    },
    // the Panel title is drawn in HTML, above the chart (core/CONTEXT.md); a
    // chart with no title of its own would otherwise get Highcharts' default
    title: {
        text: null,
    },
    xAxis: {
        lineColor: "var(--skin-ink)",
        lineWidth: 1,
        tickColor: "var(--skin-hair)",
        gridLineWidth: 0,
        labels: {
            style: {
                color: "var(--skin-ink-muted)",
                ...PAPER_CHART_TEXT,
            },
        },
    },
    yAxis: {
        gridLineColor: "var(--skin-hair-soft)",
        gridLineWidth: 1,
        lineWidth: 0,
        // written as in a sentence, over the caps `themes/theme.js` gives a legacy chart
        title: {
            style: {
                color: "var(--skin-ink-muted)",
                ...PAPER_CHART_TEXT,
                textTransform: "none",
            },
        },
        labels: {
            style: {
                color: "var(--skin-ink-muted)",
                ...PAPER_CHART_TEXT,
            },
        },
    },
    // the frame is ink, as chrome is: Highcharts' own takes the hovered mark's fill, and a
    // light tint is near invisible
    tooltip: {
        borderColor: "var(--skin-ink-muted)",
        borderRadius: 3,
        shadow: false,
        style: { color: "var(--skin-ink)" },
    },
    // under the plot, set once for every paper chart; each chart still sets `enabled`
    legend: {
        layout: "horizontal",
        align: "center",
        verticalAlign: "bottom",
        floating: false,
        backgroundColor: "none",
        itemStyle: {
            color: "var(--skin-ink-muted)",
            ...PAPER_CHART_TEXT,
            fontSize: "13px",
            fontWeight: "400",
        },
        itemHoverStyle: {
            color: "var(--skin-ink)",
        },
    },
    plotOptions: {
        series: {
            // `paperFixEdges` cuts the range inside the first and last category: a
            // column's edge points, or a line's at two categories, would fall out
            getExtremesFromAll: true,
            lineWidth: PAPER_LINE_WIDTH,
            states: {
                hover: {
                    lineWidthPlus: 0,
                    halo: false,
                },
                inactive: {
                    opacity: PAPER_INACTIVE_OPACITY,
                },
            },
            dataLabels: {
                // a figure on a mark is muted, as an axis label (`.claude/sass.md`
                // *Type*); `color` here, as it beats a `style.color`
                color: "var(--skin-ink-muted)",
                style: PAPER_DATA_LABEL_STYLE,
            },
        },
        column: {
            borderWidth: 0,
            // a surface-coloured gap keeps neighbouring bars from reading as one
            // block of colour
            borderColor: "var(--skin-paper)",
            // Highcharts rounds column corners from v11; the paper skin's are square
            borderRadius: 0,
        },
    },
});
