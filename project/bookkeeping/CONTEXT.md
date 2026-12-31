# Bookkeeping

The year's money read across apps. What a page renders today is named here, and the
sync that writes the balance rows the pages read. The Index, Month, Detailed
and the navbar's *Grafikai*, the one page of the *Summary*, are on the paper skin.

## Language

### Index

**Index**:
The page at `/`: the selected year's money across apps — accounts, funds, pensions,
debts, the month balance — in four Index Tabs. Its navbar item and its page title draw
the selected year, the title with the open tab (`2026 | Apžvalga`); there is no
*Bookkeeping* label.
_Avoid_: home, dashboard, overview (*Apžvalga* is the Index's first tab, not the page;
core's Overview is a ledger app's first tab, a different block)

**Index Tab**:
One of the Index's four views, in this order: *Apžvalga* (opened by `/`; not core's
Overview): four Cards, the Account balances table and its Check line, the Year strip,
the Forecast, the No-incomes table, the Debts table; *Fondai*: three Cards, the Funds
table, the Pensions table, the Check line; *Balansas*: the Month balance table, then the
Expenses-by-type table; *Grafikai*: the expenses-by-type chart beside the
balance-per-month chart (above it below 1200px), then the incomes-and-expenses chart
under both. Each is fetched and reloaded
whole, on every event that changes it; a closed tab reads fresh data when opened.
The Quick-add bar, on a phone the sheet its + opens, offers each Worth form as a pill
on its own tab: *Sąskaitų faktas* on
Apžvalga, *Fondų faktas* and *Pensijų faktas* on Fondai. The refresh button in
Apžvalga's and Fondai's Check line syncs every balance row of every year and reloads
the tab, the app's loading overlay shown meanwhile. The three syncs commit together or
not at all: a database failure changes nothing and swaps the Check line for its failed
state, the failure's sentence and the button, with no reload. The first load of a
balance Tab after a refresh that committed says that it ran (*Check line*).
*Grafikai* also names a section in the Main menu, a different page (*Summary*).
_Avoid_: section, panel, page, Summary Tab (the Summary's four)

**Charts**:
The Index's fourth Tab, *Grafikai* (`IndexTab("charts", _("Charts"))`): the selected
year's three charts, as *Index Tab* lists them.
_Avoid_: Summary (the navbar's *Grafikai*, every year's charts on a page of its own),
Grafikai alone (it names both)

**Card**:
One figure at the head of an Index Tab or a Summary Tab, the skin's `StatCard`, in ink: whole euros,
by core's money Card rule (`CARD_PLACES`, `money_cells.py`), but for the Summary's two
share Cards, one decimal. One figure differs: a
profit under 0,50 EUR either way keeps its cents ("0,30", "-0,30"), so it never reads
"0". No Index Card is a new figure: each is one the Index drew before it went to paper.
Of the Summary's Cards one follows the Span, the average Saved share; every other
one reads the same at each Span. *Pajamos ir taupymas*:
*Sutaupyta `<year>`*, the Index's Saved share Card under that title, for the running
year (not the header's selected year); and two new
figures, the average, titled by the Span (*5 metų vidurkis*, *10 metų vidurkis*,
*Visų metų vidurkis*), the Savings of the Span's years over their incomes (a sum over
a sum, not a mean of shares; a Coming year never; its note the years), and
*Didžiausia dalis*, of every year to the running one the largest Saved share (a
year with no incomes skipped, a tie to the later year, a Coming year never: Q06.20;
its note the year). *Taupymas*: *Vertė*,
*Investuota* and *Pelnas* (Value, Invested, Profit) of the last year with rows of the
*Fondai, Akcijos, Pensijos III* group (Q40), even one the Fund chart leaves out: a Value
of 0 with rows prints 0 €; *Vertė*'s
and *Investuota*'s notes say how much that year changed them ("+6.000"): its figure
less the calendar year before's, both as drawn (`drawn_cents`: 100,40 to 200,60 reads
"+101"), in the note's ink, its plus or minus alone telling the way; the Card's
explanation, behind its ⓘ, names the year (*Pokytis per `<year>` metus*). With no row
for the year before, the note is the year alone, unexplained. *Pelnas*' note
is its percent, then that year in brackets when it is not the running one
("30,0% (2009)", Q07.1). A user with no fund rows
draws *Vertė* and *Investuota* empty. Apžvalga: *Pinigai*
and *Turtas* (the wealth service's, its accounts part the Account balances table's total), *Vidutinės
pajamos* and *Vidutinės išlaidos* (the year's averages, as the Month balance table's
average row). Fondai: the Saved share
(the savings service's, the year's Savings, its percent the note), then
*Fondų pelnas* and *Pensijų pelnas*, the profit sum of the Funds table and of the
Pensions table, each with its percent as the note, one decimal. A figure of 0
(*Pinigai*, *Turtas*, an average in a running year with nothing in it) draws "–" as its
figure; one of these under 0,50 EUR either way rounds to a whole 0 and draws "0", never
"-0". The Saved share's Savings under 0,50 EUR draw "0" too.
A Card with nothing to show draws the StatCard's empty
form: the Saved share in a year with no Savings, the two averages in a year not yet
started, *Fondų pelnas* and *Pensijų pelnas* when their table's total profit is zero
(no rows, no row with a fresh worth, or gains and losses that cancel); a loss draws its
figure with its minus. Fondai
always draws its three Cards. On the Summary a user with no rows draws empty Cards,
*Didžiausia dalis* is empty when no year has incomes, and a base of 0 draws the
average's percent as `NO_BASE_PERCENT` (Q18, Q19, Q29).
_Avoid_: banner, tile, widget, KPI

**Worth check**:
An account's balance against its latest Worth, the Account balances table's *Delta*
column: positive green, negative `$harm`, and a check mark at zero (*Sutampa* to a
screen reader), also green. An account **not counted** (no Worth, `latest_check`
empty) draws "–" in *Turiu* and *Delta*. The total row sums the counted rows' Deltas:
the check mark when each matches, "–" in *Turiu* and *Delta* when none is counted,
and an ink "0" when they disagree but cancel.
_Avoid_: check alone (*Check* is the `latest_check` date; the Cash-flow check compares
two totals, not an account to its Worth), difference, deviation

**Cash-flow check**:
The year-end cash flow (the total row's *Pinigų srautas* cell in Balansas' Month
balance table) against the Account balances table's *Balansas* total (Apžvalga):
`match` or `mismatch`, decided in Python with both figures and their difference,
accounts less cash flow, in cents. On a mismatch each of the two cells is marked on its
own tab, with the attention wash and its "!". Read whole in Apžvalga's Check line.
Account-charged fees count as in the sync.
_Avoid_: check alone (*Check* is the `latest_check` date; the Worth check compares one
account to its Worth, not two totals), balance check, reconciliation

**Check line**:
The line that holds a balance Tab's only refresh button, *Perskaičiuoti likučius*:
on Apžvalga under the Account balances table, inside the *Sąskaitos* Panel, the
Cash-flow check read whole (quiet on a match; on a mismatch a framed note naming the
year's cash flow and the difference); on Fondai after both Panels, outside any, and
drawn when neither table is, its sentence saying when to press. A refresh that fails
in the database leaves it failed, quiet on either Tab: the failure's sentence and the
button, until the Tab next loads. The first load of a balance Tab after a refresh that
committed says, once, that it ran and, on Apžvalga, what it found: on a match
*Likučiai perskaičiuoti. Sutampa su metų pinigų srautu.*; on a mismatch the framed
note *Likučiai perskaičiuoti, bet vis dar nesutampa: skirtumas …*, which names no
cash flow; on Fondai *Likučiai perskaičiuoti.* A refresh that fails leaves the next
load its ordinary line. No table head and no Panel title holds a refresh.
_Avoid_: status bar, banner, check alone (the Cash-flow check is what it reads)

**Saved share**:
What the year's Savings took of its incomes: the Savings into every Fund, of every
Fund kind (*Pensijos*, III pillar, included), over the incomes' total. A Pension (II
pillar) is not counted. The first Fondai Card, in plain ink at any value: its figure
the year's Savings in whole euros (`1.245`), its note their share of the incomes in
percent, one decimal (`12,4%`). A year with Savings and no incomes draws the money and
no note; a year with no Savings draws the empty Card.
Computed in the savings service, not the template.
_Avoid_: savings rate, saved %, banner

**Account balances table**:
Apžvalga's Table Panel *Sąskaitos*: one row per account for the selected year, with
*pradžioje*, *Pajamos*, *Išlaidos*, *Balansas*, *Turiu* and the Worth check's *Delta*,
the account's latest Check in its tooltip, and a total row.
_Avoid_: accounts table (core's Owner table avoids it), Owner table (that lists
owners to open their edit forms)

**Funds table**:
Fondai's Table Panel *Fondai*: one row per Fund of every Fund kind but *Pensijos*
(*Akcijos*, *Fondai*), from their balance rows, with a total row whose profit is
*Fondų pelnas*.
_Avoid_: savings table, Owner table

**Pensions table**:
Fondai's Table Panel *Pensijos*: the Funds of kind *Pensijos* (III pillar) and the
Pension funds (II pillar) together, from their balance rows, with a total row whose
profit is *Pensijų pelnas*.
_Avoid_: II pillar table (it holds both pillars), Owner table

**Year strip**:
The Apžvalga line *2026 pradžioje / pabaigoje / Balansas*. *Pradžioje* is the
accounts' money carried into the year (their balance rows' past sum); *pabaigoje* is
the year-end cash flow, that start plus the year's flow, the same figure as the
Cash-flow check's Balansas cell, not an accounts total; *Balansas* is end less start.
It sits in a Panel titled with the selected year (*2026 metai*).
_Avoid_: summary, header row

**Forecast**:
Apžvalga's Panel *Prognozė*, where the selected year is heading, under the Year strip's
three titles and from its *pradžioje*. A finished year is read as it happened, so it
equals the Year strip. While the year runs: every flow of the months before the Current
month; the larger of its expenses and their median over those months, of its savings
(with the fees an account pays) and theirs, and of its incomes and its Income plans; its
Fund sales, debts and debt returns as entered; then the medians and the Income plans of
the months left. A row dated after the Current month waits for its month, which the Year
strip does not. A Coming year is forecast from its January. *Balansas* is rounded to
whole cents, and *pabaigoje* is *pradžioje* plus it.
_Avoid_: projection (the Free money chart's dashed line), estimate, plan

**No-incomes table**:
Apžvalga's Table Panel *Be pajamų*: how long the money lasts without incomes. Rows:
the money, the months it lasts with spending unchanged, and after cutting the
unnecessary expenses: the expense types the journal marks, plus *Taupymas* when it
marks Savings, whose last six months (the six whole months before today's) then count
in the unchanged spending too; columns
€ + F and € + F + P, each header ending in a "?" whose tip explains that header's
letters, one line a letter (€ – money in accounts, F – funds and stocks, P – pension
funds), the header and its "?" on one line. Its first header cell reads *Nebūtinos
išlaidos*, then the monthly sum those cuts save, muted, then a "?" whose tip lists the
cuts and ends by saying which months the sum averages. A journal that marks nothing unnecessary draws a
muted "–" for the sum, the table's empty figure, and no "?"; one whose marked expenses
cost nothing in the six months draws the "–" and the "?". A months row reads the
months to one decimal, "–" when they read 0, and is blank over no spending left
(none at all, or none once the cuts are taken off). A type titled as *Taupymas* and the
Savings are one word in the tip and two sums in the cut. Settings' part *Nebūtinos
išlaidos* shows its two months rows and its cut for the ticks not yet saved, beside
what each expense type and *Taupymas* cost a month over the same six months, ticked or
not; none spent draws the "–".
_Avoid_: no_incomes (that is the module), survival table

**Debts table**:
Apžvalga's Table Panel *Skolos*: one row per Debt type with an open Debt, *Paskolinta*
(lend) before *Pasiskolinta* (borrow); columns *Suma*, *Grąžinta* (Returned) and *Liko*
(Remaining), summed over every open Debt of that type, whatever its year, not the
selected year's; a Closed Debt is not counted. No open Debts, no Panel, and from 992px
the grid under *Sąskaitos* draws two columns, not three.
_Avoid_: debt mini-tables, borrow / lend tables

**Month balance table**:
Balansas' Table Panel *Balansas*: the year by month, a row per month (incomes,
expenses, balance, savings, the cash flow *Pinigų srautas*), then the average and
total rows. The average row's *Balansas* cell is blank, not a figure, and its *Pinigų
srautas* cell reads *Metų pabaigoje*; the total row's *Pinigų srautas* cell is the
year-end cash flow. The average row divides each column's sum over the months reached
by their count: January to this month while the year runs, all twelve once it is
over, none before it starts; a later month's rows count in the total, not in the
average. The *Skolos* Switch on its title line shows the debts' columns; a vertical
rule starts *Taupymas*, *Skolos* and *Pinigų srautas*. A month-by-row table, not a
Month table, so it has no quarter band.
_Avoid_: year balance, Month table

**Expenses-by-type table**:
Balansas' Table Panel *Išlaidų statistika*: the year's expenses by expense type, a row
per month, a column per type, then the average and total rows, the average divided as
the Month balance table's, so the types' averages add up to its last cell. A month-by-row table,
not a Month table. How a type name too long for its column reads is the builder's
(design §5).
_Avoid_: year expenses (the include), Type table (Detailed's Išlaidos table, and core's
ledger Rūšys tab), expenses-by-type chart (the Charts Tab's chart of the year's totals)

**Current month**:
The month of today's date when the selected year is today's year; a past or a coming
year has none. The Charts Tab's two month charts draw its marks paler (the balance column,
each line's point), and its tooltip says *iki šiol*. A month after it, and every month
of a coming year, is a gap on both charts unless it already holds incomes or expenses,
which draw. Each line's average rule (*Vidurkis*) averages the months reached, the
current month included: all twelve for a past year, none for a coming one, and reads the
whole euro its Card on Apžvalga reads. An average
of nought, a coming year's or a year with no incomes, draws no rule.
_Avoid_: this month, open month, running month

### Month

**Month**:
The page at `/month/` (its navbar item named by the Remembered month, its list opening
the open Tab at each of the twelve, Dienos off the page; a swap draws the item again out
of band): one month of the selected year, the Remembered month, in
two Tabs between the Month steps, *Dienos* then *Planas*, with the Quick-add
bar under them. Each Tab links the shown month's path, and is fetched and reloaded
whole on every event that changes it; its label is `$display`.
_Avoid_: month view, calendar, month tab (Expenses' Month filter avoids it), Month
table (the skin's table of twelve month columns), Current month (today's month, which
the page need not show)

**Dienos**:
Month's first Tab, opened by `/month/` or `/month/days/<month>/`: the Day table.
_Avoid_: days tab, table tab, section, panel, Index Tab (the Index's four)

**Planas**:
Month's second Tab, opened by `/month/plan/` or `/month/plan/<month>/`: five Plan
Cards, then the Plan chart beside the Last year chart, then the Free money chart.
_Avoid_: plan tab, Faktas (a column of the plan table it replaces), Plans (the app),
Index Tab

**Remembered month**:
`user.month`: the month a bare `/month/` or `/month/plan/` opens, reading it and
writing nothing. Dienos and Planas write it, when a month is opened on them by its path
(a path outside 1–12, or naming the month already remembered, writes nothing); login
sets it to today's month when it is empty.
_Avoid_: selected month (the year is selected in the header, the month is not),
current month, `?month=`

**Month steps**:
The two buttons at the ends of the row of Month's Tabs, over the Day table's edges: the
month before and the month after the one shown, each named by its month in faint
`$display` beside its chevron; each opens the open Tab at its month and remembers it;
none before *Sausis* or after *Gruodis*, where its place stays empty so the Tabs do not
move. A swap draws the row again out of band.
_Avoid_: Months line (the twelve months' filter line it replaced), month buttons (the
legacy page's), pager, arrows, prev/next, Month filter (Expenses', which has *Visi
įrašai*)

**Day table**:
Dienos' table, class `day-table`: a row per day of the month, a column per expense
type, then *Viso* (the day's expenses of every type), *Taupymas* (the day's Savings),
*Diena* (Day left) and *Likutis* (Running left), with the skin's total row. Over the
header a band row, in `$display`: a blank cell over the day column, *Išlaidos* over
the types and *Viso*, *Taupymas*
over its lone column (whose header cell names it for a screen reader alone), *Dienos
planas* over *Diena* and *Likutis*. The cells under one band label are a block, and a
gutter of paper parts each block from the next. Each row's day cell is the day
number and core's two-letter weekday (*01 Kt*), in `$body`; a zero cell is a faint
"–", and the total row's *Diena* and *Likutis* are blank. A row carries
its states from Python: weekend (Saturday, Sunday), week start (a Monday that is not
the month's first row), today, Over plan, Behind plan. Not a Month table: its columns
are expense types, not months.
_Avoid_: Month table, month-table (the skin's), spending table, calendar

**Opened day**:
A Day table row whose day cell was clicked: that day's Expenses, in the list Expenses
draws, in a row under it, fetched once; a page reload closes it.
_Avoid_: expanded day, day details

**Day plan**:
Plans' word (`plans/CONTEXT.md`), `InputRow.DAY_PLAN`; *Diena* and *Likutis* read it.
_Avoid_: daily budget, day limit, allowance (as Plans)

**Day's free spending**:
A day's expenses in every expense type not necessary (`ExpenseType.necessary`), less
that day's Exceptions in those types (`DaySpending._calculate_spending`); the expense
form refuses an Exception in a necessary type, so one is left from a type made
necessary later.
_Avoid_: day total (that is *Viso*), daily spending

**Day left**:
*Diena*: the Day plan less the day's free spending, the `day` column of
`DaySpending._calculate_spending_columns`. A day with no free spending shows the whole
Day plan; an expense dated after today already counts on its day.
_Avoid_: day balance, day residual, Viso, Remaining (Debts' *Liko*)

**Running left**:
*Likutis*: the Day lefts summed from the 1st to that day, that is the Day plan times
the day's number less the free spending so far (`full` in the same method). Not Plans'
*Residual*, whose label is also *Likutis*.
_Avoid_: Residual (Plans' month leftover), running total, balance, remainder,
Remaining (Debts' *Liko*), Year net (the Summary's *Likutis*)

**Over plan**:
A day whose Day left is below zero: its *Diena* figure wears the attention wash.
_Avoid_: overspent, warning, negative day, a month over its plan (core's Month figure
on the Plans tables)

**Behind plan**:
A day whose Running left is below zero: its *Likutis* figure is `$harm` at weight 600.
_Avoid_: negative balance, in the red, Over plan (that is one day; this is the month
so far)

**Plan Card**:
One of Planas' five Cards (the skin's `DeltaStatCard`), label in `$display`: *Pajamos*,
*Išlaidos*, *Taupymas*, *Per dieną*, *Balansas*. The fact is its figure, in ink; the
plan and the signed delta sit under it. Fact, plan and delta are `plan_fact_delta`'s:
fact and plan the old Planas / Faktas table's, the delta the difference of the two as
drawn, each rounded as its Card draws it and turned as below, so the three figures add
up (*Išlaidos* with fact 100,50 € and plan 200,49 €: `101`, `planas 200`, `+99`, where
the cents' difference reads `+100`; `drawn_cents`). *Per dieną*'s fact
is the free spending up to today divided by today's day number in today's month, and
in any other month, past or coming, the month's free spending divided by its number of
days (`DaySpending.avg_per_day`); its plan is the Day plan. The
delta is turned so above zero is the good side (income and balance fact − plan;
expenses, savings and per day plan − fact), so Savings over their plan read as a loss;
above zero green, below `$harm`, and a delta whose drawn figure reads 0 carries no
sign. Whole euros, but *Per dieną* reads one decimal (`49,5`, `50,0`) in its fact,
plan and delta. *Pajamos*, *Taupymas* and *Per dieną* read the month's own Plans, and
a row with none shows plan 0 and the delta as computed.
*Išlaidos* and *Balansas* start from the year's median Income plan (Plans'
`INCOMES_AVG`, over all twelve months, a month without Income plans counting 0):
*Išlaidos*' plan is that median less the month's Saving plans, *Balansas*' is Plans'
*Residual*.
_Avoid_: plan table, info table, KPI, Card alone (the Index's)

**Plan chart**:
Planas' chart in a Panel, beside the Last year chart from 1200 px, titled *Planas ir
faktas* with the month's name beside it in muted ink: a bullet per expense type, and one
for *Taupymas* only in a month with Savings (a Saving plan alone draws none), the fact a
bar and the plan a mark, all in `$display`: the fact's figure inside its bar's end when
within plan and the bar fits it, else past its bar or mark, whichever reaches further,
and the plan's figure above its mark (none for a plan of 0). A bar is in one of three
states, compared in whole cents, each named in its legend: **within plan** (*plano
ribose*, fact ≤ plan), **up to 110 %** (*iki 110 %*, fact ≤ 110 % of plan), **over
110 %** (*virš 110 %*, above that, and any spending on a bullet with no plan).
_Avoid_: targets chart, bullet chart alone, second chart (the expenses chart, retired)

**Last year chart**:
Planas' chart beside the Plan chart, titled with the month and *ir pernai*
(*Lapkritis ir pernai*): per Plan chart row this month's sum against the same month
last year, over the days its state gives: today's month both years to today's day
(*iki 19 d.* beside the title) and last year's whole month a mark, none for 0; a past
month both whole months; a coming month last year's whole month alone. Whole euros; no
threshold, no harm colour. The sums are `build_last_year_chart`'s; the drawing is
`chart_month_last_year.js`'.
_Avoid_: comparison chart, year-over-year, YoY, previous year chart

**Free money chart**:
Planas' third part, a Panel across the width under the Plan chart, titled *Laisvi
pinigai* with the month's name beside it in muted ink: the month's free money left,
day by day, both lines counting what Running left counts (the Day's free spending
against Plans' *Laisvi pinigai*, `CalcRow.EXPENSES_FREE`). The **plan line** is that
free money less the Day plan times the day (`teoretical`), from the free money less one
Day plan on the 1st to Plans' *Residual* on the last day, flat in a month with no Day
plan; the **fact line** is the same free money less the free spending summed to that
day (`real`), so the gap between the two on a day is its Running left. Today's month
draws the fact line to today, a dashed **projection** from today's fact to the month's
end at *Per dieną*'s fact (`avg_per_day`), none on its last day, and a *Šiandien*
rule; a past month draws
its whole fact line, a coming month the plan line alone. An expense dated after today
is on no line. Below 0 a harm-tinted band and an ink rule at 0; whole euros, figures
only on today's fact and the projected end. The lines and today's day are
`build_free_money_chart`'s; the drawing is `chart_month_free_money.js`'.
_Avoid_: forecast, burn-down, budget chart, Running left chart (the Day table's column)

### Detailed

**Detailed**:
The page at `/detailed/` (navbar *Detali*): the selected year's money by month, one
row per income type, saving type or expense name. Three Tabs — Pajamos, Taupymas,
Išlaidos — with Pajamos the default. A place to look a line up and to see where
the money goes; it reads no Year boundary and carries no threshold.
_Avoid_: breakdown, details, report

**Type table**:
One expense type's table on the Išlaidos tab: a Table Panel titled with the type
alone, a row per expense name. The Type tables come by their Total column, biggest
first, equal totals by type title. Its rows open by the Total column too, biggest
first; each re-sorts its rows on its own, independently of the others, and keeps its
order through a save (`order-<slug>`, which its table carries for the Tab's reload).
The page's address holds the order of each table sorted (`js/detailed_sorts.js`), and
the open Tab's button and its reload load that address, so a refresh, Back and a switch to another Tab
and back keep it. Pajamos and Taupymas each have one table, sorted by `order`, and no
Type table.
_Avoid_: category, category table, group

**Month table**:
The paper design of a table with twelve month columns: the title column sticky,
scrolling inside its container on a phone. `.month-table` in
`sass/sass/skin/_month_table.scss`; each month header names its month by the dictionary
abbreviation (*Saus.*) at every width, under a quarter band (`<c-quarter-band>`), as
`<c-month-headers>` does for Plans' plan and calculation tables. Detailed puts the same
list (`MONTH_ABBREVIATIONS` in `core/lib/translation.py`) each inside a `<c-sort-th>`.
_Avoid_: plans table, wide table, pivot

**Total column**:
The last column of a Month table on Detailed, *Viso*: a row's sum over the year, in
ink at weight 600 behind a thin rule. The row sum; the column sums are the total row
in `tfoot`.
_Avoid_: sum column, total_col (that is the data key, not the word)

**Share**:
A Type table's part of the Išlaidos tab's whole: its Total column over the sum of
every Type table's Total column, in the table's subtitle. Read as whole percent,
`< 1%` under half a percent, never `0%`, and `> 99%` from 99.5 % up to the whole; `100%`
only for the whole.
_Avoid_: percentage, weight, portion

### Summary

**Summary**:
The page at `/summary/` (*Grafikai* in the Main menu, the four Summary Tabs under it): every
year's money, the app's one all-years view, in four Summary Tabs, the Span beside them.
*Summary* is the word in code and urls (the navbar's section key and its rule in
`core/context.py` say `charts` today); *Grafikai* is its Lithuanian label alone. Core's
*Overview* avoids "summary", core's *Type table* "summary table" and the Year strip
"summary", so the word means this page alone.
_Avoid_: Charts (the Index's *Grafikai* Tab), Grafikai in code, overview (core's
Overview), summary table (core's Type table), dashboard, report

**Summary Tab**:
One of the Summary's four views, in this order: *Pajamos ir išlaidos* (`summary/balance/<span>/`,
also opened by `/summary/` at 5 years): the Incomes and expenses chart across the width, then the
Monthly incomes chart beside the Income types chart from 1200 px; *Pajamos ir taupymas*
(`summary/saved/<span>/`): three Cards (*Sutaupyta `<year>`*, the Span's average, *Didžiausia dalis*),
the Saved chart; *Taupymas* (`summary/funds/<span>/`): three Cards (*Vertė*,
*Investuota*, *Pelnas*), the six Fund charts; *Išlaidos* (`summary/expenses/<span>/`): the Picker, the
Chips, a Small chart per chosen item, the Expenses-by-year table. Each is fetched and
reloaded whole, at the open Span. Its keys are not the Index Tabs': Balansas and Fondai
are the Index's, whatever a Summary path spells.
_Avoid_: Index Tab (the Index's four), page (the four legacy pages it replaces), section

**Span**:
The years a Summary Tab draws, one of three at the Tab row's right end (on a line of
its own under the Tabs below 840 px), in this
order: *5 metai*, *10 metų*, *Visi metai*. The first two keep the last 5 or 10 calendar
years ending at the running year, whether a year has rows or not, so a chart with fewer
years draws what it has, and every year after it (core's *Coming year*, Q04.6);
*Visi metai* keeps every year, a value of its own, not an empty one or a large number.
Read once from the path (`5`, `10`, `all`; any other value answers 404), carried from
Tab to Tab; not saved on the user, so a fresh visit opens on 5. A service cuts its years to it after each year's figure is computed, so a year's
figure is the same at every Span; no template or script slices. A table's total row sums
the rows shown. Of the Cards only *Pajamos ir taupymas*' average follows it, less the
Coming years (*Card*).
_Avoid_: period, range, filter (the line, not the value), Year boundary (core's, a year
to today), Selected year (core's, the header's)

**Incomes and expenses chart**:
*Pajamos ir išlaidos*' Panel across the width, two panes: on top each year's incomes, a
`$data` line, and expenses, a `$harm` line; below, the Year net bars. Its tooltip names
all three.
_Avoid_: balance chart, incomes-and-expenses chart alone (the Index's *Grafikai* has
one of the selected year's months)

**Year net**:
*Likutis* on the Incomes and expenses chart (`year_net`): a year's incomes less its
expenses, a bar per year with its figure in ink above it. A year that spent more than
it earned is a **deficit** year (only expenses is one): its bar `$harm`, under the zero
rule, its figure read by its minus, the state from Python. A year with neither incomes
nor expenses between the first and last years holding them (Q05.14), or with both
equal, draws a 0 bar with no figure and no deficit state; only incomes is a surplus.
_Avoid_: Year balance (`lib/year_balance.py`'s `YearBalance`; the Month balance table
avoids it), Running left (Month's *Likutis*), Residual (Plans' *Likutis*), balance,
Loss (a fund's, not a year's spending)

**Monthly incomes chart**:
*Pajamos ir išlaidos*' Panel *Vidutinės pajamos per mėnesį*: per year, the average
per month of the salary (incomes of type `salary`) as a pale area and of all incomes as
a line (*Atlyginimas*, *Visos pajamos*), the running year's over its months reached;
only the two figures of the last year holding them are printed (a Coming year draws a
gap, so the year before it prints; Q05.4), the rest in the tooltip. A year without
salary draws salary 0.
_Avoid_: salary chart, Pajamos (the legacy page's title of two charts)

**Income types chart**:
*Pajamos ir išlaidos*' Panel *Pajamų rūšys*: per year a 100 % stack of the income
types, by descending total over the shown Span (a tie by the Lithuanian key) from the
bottom: the biggest the light tint, the second the heavy tint, the next three olive,
ochre and violet at half strength inside their full edge, the rest greys, each paler
(Q19.1–2, O19.3); only the biggest type's share is printed, inside its bar, when
every such bar is wide enough, in a year it earned (Q05.15) and whose bar is tall enough
(Q05.21). A year with no incomes draws no bar. The legend sits under the chart.
_Avoid_: Share (Detailed's), types chart

**Saved chart**:
*Pajamos ir taupymas*' chart, one pane on the money axis: each year's incomes, the
light tint, with its Savings inside it, the heavy tint (Q21.3). Just above the Savings
it prints the year's Saved share, a whole percent (`< 1%` and `> 99%` at the ends),
and the tooltip says it to one decimal on a line of its own, *Dalis* (B32, Q23.1); a
year with no Savings or no incomes has none, and under 30 px a year the tooltip alone
says it.
_Avoid_: savings chart, Fund chart (Taupymas')

**Fund chart**:
One of *Taupymas*' six charts, each a group of Fund kinds or the Pension funds
(*Pensijos II*), in this order: *Fondai, Akcijos*, then *Fondai, Akcijos, Pensijos
III*, each across the width, then *Fondai* · *Akcijos* and *Pensijos III* · *Pensijos
II*, two in a row; past 15 years in any chart drawn (after the Span's cut), all six
one a row (bookkeeping-charts-paper-skin 20). A bar per year, its filled height the
Value: the Invested part the light tint, the Profit above it the heavy tint; in a loss
year the fill stops at the Value and the Loss is the harm pair above it. The Value is
printed above each bar; the tooltip names Value, Invested, and Profit or Loss as one
signed figure with its percent ("Nuostolis: -200€, -13,3%", Q07.3). A year whose Invested
is below 0 (sold for more than was paid in) draws nothing under the axis: Profit fills
the bar to the Value, and the tooltip and *Investuota* print the real figure (Q07.2). A
group with no rows draws the skin's notice.
_Avoid_: savings chart, Funds table (Fondai's), Pensions table

**Value**:
*Vertė*: a Fund chart's bar height and the first Taupymas Card. A year's sum of its
group's balance rows' `market_value`, over the rows that show a profit (core's
`profit_sums`: a fresh worth not 0, or a sale in the Close year); `total` in
`services/summary_funds.py`. It is Invested plus Profit. A year is drawn up to the
running year when its Value or its Profit is not 0. Derived by the sync, never entered.
_Avoid_: Worth (the entered amount the rows read), total (the data key), market value,
balance

**Invested**:
*Investuota*: a year's Value less its Profit (`year_sums`: `invested =
total − profit`), that is the rows' money put in, plus their purchase fees, less what
their sales took out (`sold`, net of the sale fee: `sold_fee` is not subtracted again;
user, 2026-10-10), each a running total to that year (`_add_running_totals`), not that
year's flow. The light part of a Fund chart's bar, up to the Value in a loss year.
_Avoid_: incomes (the balance row's field, the money put in to that year alone), contributions,
cost

**Profit**:
*Pelnas*: a year's sum of its group's balance rows' `profit_sum` (Value plus sales,
less the money put in and its purchase fees, per row, each a running total to that
year; a sale's fee is already out of `sold`), signed.
Its percent is the profit over the group's money put in to that year, less the money
switched between Funds within the group up to that year (`switched_within_years`, as
the Funds table takes it off), one decimal; a base of 0 or less gives `NO_BASE_PERCENT`
(0.0), drawn as a 0 percent is (granted, *Avoid None* 4). The third Taupymas Card,
for the *Fondai, Akcijos, Pensijos III* group, is drawn as Fondai's profit Cards are
(`lib/profit_card.py` `profit_card`, its `profit` cents rule): ink figure and percent note, a loss read by
its minus, the empty Card at a profit of 0. Not *Fondų pelnas*, which leaves out
*Pensijos*.
_Avoid_: gain, return, yield

**Loss**:
*Nuostolis*: a year whose Profit is below 0: the invested money that is gone, Invested
less Value (the Profit without its minus). Drawn in the harm pair above a Fund chart's
fill; a year with a Profit of 0 or more has none.
_Avoid_: negative profit, deficit (Year net's state)

**Picker**:
*Išlaidos*' checklist of what its charts and table show: a search box (*Ieškoti
rūšies*) over each expense type with its all-years total and its expense names indented
under it. A tick redraws the results at once; there is no submit button. The choice is
the URL's `types` query, so Back and a shared link keep it; a URL with none opens the
user's six biggest expense types by all-years total, and nothing ticked draws the
skin's notice. Left of the results from 992 px; on a phone a closed *Rūšys (n)* line.
_Avoid_: filter form, Filtruoti (the legacy button), list box, selector

**Chip**:
One chosen Picker item drawn above the results, an expense type or a name titled with
its type (*Būstas / Kita*); its × unticks the item through the Picker.
_Avoid_: tag, pill (the Quick-add bar's), sort chips (core's Sort control avoids them)

**Small chart**:
One chosen Picker item's chart in *Išlaidos*: a light tint column per year of the Span,
the item's name and its total over the Span above it, every Small chart on one y scale
so their heights compare, three a row beside the open Picker (two above a phone, one
on it), a column kept empty when fewer are chosen; no legend.
_Avoid_: expenses chart (the legacy page's one chart of every choice), mini chart,
sparkline

**Expenses-by-year table**:
*Išlaidos*' Table Panel *Išlaidos pagal metus*: a row per year of the Span, newest
first, a column per chosen item, *Viso* the last column and the last row, in its own
scrolling box. *Viso* counts each expense once.
_Avoid_: Expenses-by-type table (Balansas' month-by-row table), Type table

### Sync

**Owner**:
What a balance row belongs to: an account, a fund (`SavingType`) or a pension type.
_Avoid_: category (that is the frame's `category_id`, not the word), type

**Balance row**:
One owner's money for one year: `AccountBalance`, `SavingBalance` or
`PensionBalance`, each naming its owner's key in `owner_field`. All three share core's
abstract `BalanceRow` (`year` and the Check); the last two its `ProfitBalance`, a row
that can show a profit, which returns its owner from `owner`. Derived, never entered: a
save or delete of anything that moves an owner's money re-syncs the whole journal's rows
of that kind. An owner's years run from its first row to the journal's last entry of
that kind plus one year, so an open owner's last row holds no entry, or to a later Close
year of any owner with rows (none past `LAST_ROW_YEAR`); never past its own Close year.
A year past them reads the last row of each owner open in it
(`BalanceModelService.year`); nothing is stored for it, so the Summary, which reads the
stored rows, draws no such year. A pension type's rows are built like a fund's, by
`SavingBalanceRows` in `lib/balance_rows.py`. A row's sums are signed integer cents, so
entries each under the money forms' limit (`MONEY_MAX`) that together pass 21 474 836,47
on one owner answer 500, the last one stored, until it is deleted: accepted (user,
2026-12-24). A fund's or pension's percent stored by the code before
2026-12-24's keeps two decimals and can read 0,1 off until the user's next sync, the
refresh button's among them: no migration rewrites it (user, 2026-12-24).
_Avoid_: balance table, snapshot, cache

**Close year**:
`closed` on an owner: the last year it has balance rows. Empty means open. Saving the
owner re-syncs all its journal's rows of that kind: a close drops the owner's later
years, and one past the years the journal would otherwise have lays rows up to it for
every owner open in them (*Balance row*). Clearing it undoes both, but for the years
another owner's Close year still reaches.
_Avoid_: close date, end year, closing date

**Worth**:
A dated amount the user reads off an owner: `AccountWorth` (an account's *have*),
`SavingWorth` (a fund's market value), `PensionWorth`. Entered, unlike a balance row.
_Avoid_: valuation, snapshot, reading, Value (the Summary's sum of a year's balance
rows, which the sync derives from the Worths)

**Check**:
`latest_check` on a balance row: the date of the owner's latest worth up to that
year. Empty means never checked, so years before an owner's first worth stay empty.
_Avoid_: check date, last update, Worth check and Cash-flow check (those compare
amounts; a Check is only a date)

**WIRING**:
The table in `tests/signals/test_signals_wiring.py`: for each sender, the receivers
one save and one delete reach (syncs, close year, first record), in call order. Who syncs what is read there, not
from the decorator stacks in `signals.py`.
_Avoid_: registry, signal map
