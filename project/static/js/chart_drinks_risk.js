// Weekly's and Heavy days' bars: the service names each bar's Risk band, this table the
// band's marks: the plain reading, the near step, the harm pair (Q21.8)
var DRINKS_RISK_BANDS = {
    low: { ...PAPER_MARK_COLOURS.data, tipClass: "chart-tip--data" },
    // no class, so the tooltip's ink: the near step fails AA as text, and harm text
    // is the threshold's
    medium: { ...PAPER_MARK_COLOURS.near, tipClass: "" },
    high: { ...PAPER_MARK_COLOURS.harm, tipClass: "chart-tip--harm" },
};

function drinksRiskBars(chartData) {
    return chartData.data.map((y, i) => ({
        y: y,
        ...DRINKS_RISK_BANDS[chartData.states[i]],
    }));
}

// An axis' `softMax`, past its highest rule: however low the figures, the axis ends on
// a tick above the rule, room for the rule's label
function drinksRuleSoftMax(ruleValue) {
    return ruleValue + 0.5;
}

// The guideline's and the threshold's rules; `ruleText(name, value)` words a label.
function drinksRiskRules(chartData, ruleText) {
    const rule = (value, color, name, state) => ({
        color: color,
        width: 1.5,
        dashStyle: "Dash",
        value: value,
        zIndex: 5,
        label: paperRuleLabel(ruleText(name, value), state),
    });

    return [
        // the soft harm step is a mark colour and fails AA as text
        rule(chartData.low_risk, "var(--skin-harm-soft)", chartData.text.guideline, "muted"),
        rule(chartData.high_risk, "var(--skin-harm)", chartData.text.high_risk_guideline, "harm"),
    ];
}

// px between a label's chip and a rule, past the rule's own half width
var DRINKS_RULE_CLEARANCE_PX = 1;

// A chart's `render` hook: high bars squeeze the rules together until the threshold's
// runs through the guideline's label. This moves the labels clear of both rules.
function drinksClearRuleLabels() {
    const axis = this.yAxis[0];
    const [guideline, threshold] = axis.plotLinesAndBands.filter((line) => line.label);
    if (!guideline) {
        return; // no bars, as in a Coming year: Highcharts draws no rules
    }

    const ruleY = (line) => axis.toPixels(line.options.value);
    const chip = guideline.label.element
        .querySelector(".chart-rule-label")
        .getBoundingClientRect();
    // measured, as the face sets the chip's height and its place from the label's `y`
    const inset = chip.top
        - this.container.getBoundingClientRect().top
        - guideline.label.attr("y");
    // the chip's top where `paperRuleLabel` hangs it
    const hung = (line) => ruleY(line) + line.options.label.y + inset;
    if (hung(guideline) > ruleY(threshold) + DRINKS_RULE_CLEARANCE_PX) {
        return;
    }

    const place = (line, chipTop) =>
        line.label.attr({ y: Math.round(chipTop - inset) });
    const air = ruleY(guideline) - ruleY(threshold) - chip.height;
    if (air < 2 * DRINKS_RULE_CLEARANCE_PX) {
        // no room between the rules: both labels over them, in the rules' order
        place(guideline, hung(threshold));
        place(threshold, hung(threshold) - chip.height);
        return;
    }
    // midway between the rules
    place(guideline, ruleY(threshold) + air / 2);
}
