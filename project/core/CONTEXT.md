# Core

The pieces every paper page shares. Only what a page renders or reads today is named here.

## Language

### Page shape

**Tab**:
One of a paper page's views, opened from the subnav: a button whose GET loads it into
`#tab_content`. The server draws the open one marked (`TabViewMixin` hands each Tab its
open state beside its url). The subnav sits outside the swap: Alpine's `tab` marks a
clicked Tab before its load, and once the last load ends the mark is on the Tab drawn. A
load that fails leaves the address and the title as they were. A clicked GET into
`#tab_content` replaces any still in flight, so the last control clicked is the one drawn.
A save's reload waits for a clicked load, and a later click cancels one already sent.
Either way the Tab drawn is then asked for, unless a click made after that reload was sent
drew it whole, or it holds a form saved into it. A reload that sends the Tab's fields
(`reload_fields`, Detali's orders) also waits for a part of the Tab still loading, and
so does a click on the open Tab's own button there.
_Avoid_: page, section, view, panel

**Panel**:
A block on a paper page: its Panel title, an optional subtitle, then a chart, a
Calendar, a ruler or a table. `<c-panel title="…">`. A Panel that holds a figure is
framed, because a plot has no edge of its own.
_Avoid_: card, box, widget, section

**Panel title**:
The display-face title, written as in a sentence, that opens a Panel, an HTML `<h2 class="panel__title">`. A chart
inside the Panel sets no title of its own. What the title is of (Planas' month) sits
beside it, quieter, as `.panel__aside` in the `title_control` slot.
_Avoid_: header, heading, chart title

**Table Panel**:
A Panel whose content is a table: `<c-panel table title="…">`. It keeps its Panel
title, subtitle and id, and has no frame, because the table's header band and rules
already give it structure. A tab whose one listing is a table has no Panel at all.
The rule for a new page:
[paper-migration §11](../../.plans/playbooks/paper-migration.md).
_Avoid_: bare panel, frameless panel, table card

**Switch**:
A two-state control that shows or hides part of a page: a track and its label,
`<c-switch model="open">label</c-switch>`, a `<button role="switch">` whose
`aria-checked` and press follow the caller's Alpine variable `model`. The caller owns
the `x-data` and the `x-show`s; on a Panel title it sits in the `title_control` slot,
wrapped in `.panel__control`, at the line's right end; in a Closed fold, above the
closed table. Drawn in ink, off and on.
_Avoid_: toggle, checkbox, show/hide link

**Main menu**:
The row at the top of every page, `nav#main-nav`, in tiers: the Selected year and the
remembered month; what is opened often; what is opened seldom; the user at the right. A
superuser sorts the sections into the two middle ones in Settings, for themselves alone
(`User.menu_sometimes`); an invited user keeps the app's. One left empty is not drawn. *Daugiau*, after the last section, lists with their Tabs or
Counters the sections the bar has no room for, the last ones first to go, and is not drawn
when all fit (`js/main_menu.js`). A name opens its page and
the chevron beside it its menu, a Dropdown; a name with no page (*Daugiau*, the user's)
opens its menu itself. A menu with no row has no chevron. A phone keeps the first tier and
☰, which opens the rest as a sheet: the sections of
[`core/nav_sections.py`](nav_sections.py) under *Dažnai* and *Kartais*, then the user's.
_Avoid_: toolbar

**Modal**:
The `<dialog>` a form or an image opens in, over the page, and `js/modal.js`, which opens
and closes it.
_Avoid_: popup, window

**Failure line**:
What says that a save or an opening failed. An open form's stands in its Modal
(`.modal-stale`); the page's, over the menu (`.page-stale`), tells of a form left before
its answer, of a Modal that did not open and of a stale token outside one, and holds the
words of them all. A server's error or no answer leaves it unknown whether the row is
stored: the line sends the user to the list, which is read anew once the form is left. The
next save stored from a Modal's form or the quick-add sheet removes it: a refused form, a
balance refresh or the late answer to a save sent before the failed one does not. A later
failure stands beside the unknown one. Any save taken removes a stale token's words, and
the next Modal opened a failed opening's.
_Avoid_: toast, error banner

**Dropdown**:
The box a click opens over a page: a menu, a picker's calendar.
_Avoid_: popover (the HTML attribute's name), popup, flyout

**Search help**:
The **?** at the search field's end and the card it opens, a Dropdown: examples a click
types and runs, each with what it finds. `cotton/search_form.html` draws it on every page with a
search form; the page passes its `example`, `fields`, `category_fields` and, when its
search reads another date than the entry's (the Book list's start), `date_label`. Esc, a
click outside and a search close it.
_Avoid_: tooltip, popover, help table

**Sort header**:
A table's head cell that orders the table by its column: a button that loads the
table's url with `order=<key>`, the shown order's header among them. Each column has one
direction, its `Column`'s `descending` (the name ascends, a figure descends), which the
header's arrow follows; the sorted header carries `aria-sort` and keeps its arrow, the
others show theirs on hover or focus. `prefix` names the button
`<prefix>-sort-<key>`, so a keyboard sort keeps the focus on it; the placeholder copy
the sticky head leaves in its place keeps no id. `<c-sort-th>` takes a state, never a
class: `column="total"` for a Month table's last. A first column needs no state: the skin sets
it left.
_Avoid_: sortable th, sort link, column header

**Sort control**:
The *Rūšiuoti:* line above a sortable table, `<c-sort-control>`: each pick a button
that loads its order as its Sort header does, the shown one `aria-pressed`. On
Išsamiau, *Pavadinimas*, *Viso*, *Šis mėnuo* (today's month, in the year shown) and a
*Kitas mėnuo* list of the other eleven months; on *Rūšys*, every column by its header's
label. It and the headers read one column list. `prefix` names each pick
`<prefix>-pick-<key>` and the list `<prefix>-months`, as a Sort header's; `push` pushes
the order to the address, as the *Rūšys* head does.
_Avoid_: sort bar, sort chips, sort dropdown

**Lead cell**:
The cell of a row whose text opens the row's edit form: `<c-lead-cell url="…"
class="…">text</c-lead-cell>`, a button in `$ink` on a dotted `$ink-faint` underline,
with `title` *Redaguoti*. It is the row's first cell, but a Book's, which is its title. A
cell with no `url` is refused: a row that opens no edit form (a Closed Debt's Return, a
user in the Users list) keeps a plain cell. The double-click of a row that can be edited
(`<c-edit-row>`, written out by hand in the Expenses list) opens the edit form too, the
cell's free area beside the text included; a double-click on the text button opens that
form once and never reaches the row. Every paper table whose rows open an edit form
draws it.
_Avoid_: edit link, name cell, action cell, edit-col

**Bin cell**:
The last cell of a row in a table whose rows can be deleted: `<c-bin-cell url="…" />`,
its bin opening the delete confirmation, with `title` *Trinti*. The bin is `$ink-faint`,
and `$harm` while its row is pointed at or it has keyboard focus. With no `url` the cell
is empty and keeps the row's column (a Closed Debt's Return, Plans' Calculations). A
double-click on the bin opens its form once; one beside it in the cell is the row's. The
column's head is blank. A table that only edits (an Owner table) has no such column.
_Avoid_: delete column, action cell, delete-col

**Empty mark**:
The faint "–" (`money_cells.NOTHING`) a paper table's cell draws for a figure that
reads 0 or has no data, its `data-cell="empty"` fading it to `$hair`.
`cellformat` and `cell_state` judge a figure by its drawn cents; `{% empty_mark %}`
draws it where a cell already knows it has no figure; `empty_mark_state` reads it
back from text Python drew (the Type table). Not a blank cell, which is a cell with no
meaning (an average's Balance), `data-cell="empty"` with no text.
_Avoid_: dash, nothing, blank

**Figure cell**:
A paper table's cell for one figure, every app's: `<c-figure-cell :value="…">`, a `<td
class="main__figure">` whose `data-cell` carries the figure's state (`empty` for the
Empty mark). The value is money with cents. In its place, `number` draws a figure that is
no money (servings, a quantity, months) at `places` (`whole`, `tenths`, or two decimals),
`percent` a fund's percent in one decimal, signed by its profit, and `worth_check` a
Worth check's verdict, with no `data-cell`: `match` a check mark, `mismatch` the signed
delta, an ink 0 where a Total's rows cancel. `drawn` draws text Python already drew (a
Type table's sums and shares); on the Empty mark its `data-cell` is `empty`. `empty` is
a cell with no meaning, blank.
`signed` signs the value (`data-sign`), `check` carries the Cash-flow check's
`data-check`, `live` an Alpine expression in cents that redraws the value on the page,
`fold` hides it on a phone as its header, `group` opens a column group, `colspan` spans
columns, `show` is its `x-show`, `column="total"` marks a Month table's Total column,
as `<c-sort-th>` its header, and `class` adds an app's own state class beside
`main__figure` (plans' `plans-table__over`), as core names no app's class. A Month
figure is one.
_Avoid_: money cell, number cell, figure td

**Month figure**:
A month's cell in a Month table, a Figure cell: `<c-figure-cell :value="…">`, the money
with cents, the empty mark for a month with nothing; its `data-cell` carries the value's
state. Detailed's Total column passes `column="total"`; plans' `class` marks a month
over its plan (`plans-table__over`). Detailed's tables (their Total column too) and
Plans' plan and Calculations tables draw it.
_Avoid_: month cell, figure td, `<c-month-figure>` (merged into the Figure cell)

**Tip**:
A bubble of text that opens over a trigger on hover or focus: `<c-tip side="bottom"
text="…">trigger</c-tip>`, a `<span class="tip">` whose `data-tip` the bubble draws.
`side` places it (`bottom`, `right`); `class` adds a class beside `tip` (`hint`, for
the circled "?" of a Panel title or a header); `wide` stretches the trigger across
its cell, so the whole cell opens the tip.
A screen reader hears `label` as the trigger's name and `description` as what the
tip adds, so a hint whose text is its label carries no description. The trigger takes
the focus.
_Avoid_: tooltip, popover, hover text

**Quick-add**:
The bar at the foot of every page with the main menu, outside the swapped tab: the Year
rule, the pills that open the page's own add forms, where it has any
(`<c-quick-add.pill>`, or `<c-quick-add.link>` for a page of its own), and the Launcher's
button at its right. Its one line is the Year rule: its buttons are words with no frame,
a wash under the pointer alone, a ring on keyboard focus. A link stands last and apart,
as it opens a page. A pill shown on one tab only takes `tab="<name>"`. What is no pill,
the Counter menu and Drinks' units, goes in the `controls` slot. A phone keeps those, in a
row of their own, *Išlaidas*, *Gėrimą* and +, on every page; a page's own pill for a drink
(`quick` slot) takes *Gėrimą*'s place. The page's pills are in the sheet + opens (the
Launcher).
_Avoid_: add buttons, action bar, FAB

**Year rule**:
The Quick-add's top edge, drawn as the user's year: ink up to today, hair after it, the
year's length (365 or 366) at its end. *34-oji diena* ends at today, only while the year
is running: a past year is all ink, a Coming year all hair, both with the length alone.
Early in the year it starts at the bar's left edge, over the ink; late in it, it takes
the length's place. A phone's narrow bar does both for longer.
_Avoid_: day count, progress bar, day of year

**Add-action**:
What one button adds: a row of `ADD_ACTIONS` ([`core/add_actions.py`](add_actions.py))
holding its words and its url. A Quick-add pill names it by key, `<c-quick-add.pill
action="expense">`, and draws the Launcher's word (*Išlaidas*, not *Pridėti išlaidas*)
with `listed`, as Month's pills and a phone's pair do; one that opens a page, not a
form (*Importuoti čekį*), is a `<c-quick-add.link>`. A url that names the page's object
takes it as `:pk`.
_Avoid_: add button, shortcut

**Launcher**:
The list Ctrl K, or *+ Pridėti* at the Quick-add's right, opens on a page with that bar:
every Add-action that has a group, in its two groups (*Įrašą*, *Sąrašo eilutę*), which
typing narrows and Enter opens. A `<dialog>` of its own (`<c-launcher>`,
`js/launcher.js`), shut before a form opens in the Modal. On a phone it is a sheet with no
filter: the pills of the page and its open Tab that are in neither group, under *Šiame
puslapyje*, then *Išlaidas* and *Gėrimą* as tiles, then the groups.
_Avoid_: command palette, search

**Overview**:
A ledger app's first tab (Incomes, Expenses): three stat cards — this year, per month,
largest type — above a Panel charting this year's months against last year's, both to
the Year boundary. `Overview.build` in [`core.lib.overview_cards`](lib/overview_cards.py)
makes both; the app gives its service, its type field and its largest-type explanation.
_Avoid_: dashboard, summary, Apžvalga in code

**Type table**:
A ledger app's Rūšys tab (Incomes, Expenses): one row per type, this year, last year,
share of the year and last date, with a total row. [`core.lib.type_table`](lib/type_table.py)
holds the columns, the pk-keyed figures, the cells and the total; `TypeOrder` takes the
app's name-column label and its last-date key and label (`last_income`, `last_expense`)
and gives the `columns` the headers and the Sort control read; the app adds its own rows.
_Avoid_: category table, summary table

**Owner table**:
A Tab's list of owners (Accounts, Funds, Pension funds) by name, each row opening its own edit form:
`<c-owner-table>` takes the rows, a header and the url name of the edit form, which must
reverse; a closed row is struck through, captioned *uždaryta* and its year.
_Avoid_: accounts table, list

**Closed fold**:
An Owner table of the owners open in the viewed year, or the shared notice when none is,
above a Switch that unfolds a second Owner table of those closed before it, the Switch
drawn only when one is, off on every load, in line with the table's names (Sąskaitos,
Fondai; II pakopos fondai passes no closed rows, so it never draws one).
[`core/closed_fold.html`](templates/core/closed_fold.html)
takes `rows`, `closed_rows`, `header`, `url_name` and the Switch's `label`;
`ClosedFoldTabMixin` (`core/mixins/tabs.py`) reads both lists for a tab.
_Avoid_: accordion, scope, show closed, archive

### Time

**Selected year**:
The year the header's year menu selects, kept on the User
(`User.selected_year()`); every page reads its figures for it. The first login sets it
to the current year; it is not necessarily the current one.
_Avoid_: current year, user year, active year

**Year boundary**:
How far into a year a metric may read: today while the year is still running,
Dec 31 once it is over, nothing yet for a Coming year — and, for the year before it,
only as far as the same month and day (today, for a Coming year). The rule lives in [`core.lib.year_boundary`](lib/year_boundary.py);
every app that reports a year reads it there. Do not re-derive it.
A view builds one from the Selected year and today's date for core's widgets; a
service takes `year` and `today` and builds its own.
_Avoid_: cutoff, year end, clipping

**Coming year**:
A Selected year after today's: the year menu offers the next one so records can be
dated ahead. None of it has passed, so a figure per day or per week has nothing to read;
its records still list.
_Avoid_: future year, next year

### Data

**Model service**:
An app's read gateway to one model, scoped to the user's journal:
`get_queryset()` holds the scope, `items()` the rows a page lists, and
`year(year)` a year's rows for a dated one (`DatedModelService`); a balance
one (`BalanceModelService`) gives a year past its last rows each open owner's
last row. Every one is built from a real user only: `BaseModelService.__init__`
([`core.services.model_services`](services/model_services.py)) refuses a
missing or anonymous one, so a subclass adds no user check of its own.
_Avoid_: manager, repository, DAO
