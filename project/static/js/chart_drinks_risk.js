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
