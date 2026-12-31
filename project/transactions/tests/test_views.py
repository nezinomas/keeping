import json
import re
from datetime import date
from functools import partial

import pytest
import time_machine
from django.forms.models import model_to_dict
from django.test import Client
from django.urls import reverse

from ...accounts.tests.factories import AccountFactory
from ...bookkeeping.tests.helper import quiet_build
from ...core.lib.money_cells import NOTHING
from ...core.tests.utils import (
    BIN_HEAD,
    FILLED_FIGURE,
    FOLD_SWITCH,
    FOLDED,
    INVALID_CHOICE,
    OPTIONS,
    PAPER_PARTS,
    PICK,
    account_closed,
    acts_both_ways,
    both_ways,
    closed_fold,
    count_queries,
    delete_question,
    divider,
    element,
    field_errors,
    field_value,
    flat_figure_cells,
    form_posts_to,
    head_cells,
    hook,
    lead_cell_forms,
    lead_text,
    nav_tabs,
    paper_page_parts,
    quick_add_pills,
    select_year,
    tab_fragment,
    view_for,
)
from ...savings.models import SavingBalance, SavingType
from ...savings.services.model_services import SavingTypeModelService
from ...savings.tests.factories import SavingFactory, SavingTypeFactory
from .. import models, views
from ..tabs import TABS
from .factories import SavingChangeFactory, SavingCloseFactory, TransactionFactory
from .kinds import KINDS, by_fund_move, by_kind

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("quiet_syncs")]


CHECKED_BOX = re.compile(r'<input type="checkbox" .*? checked>')
OPTION = re.compile(r'<option value="(\d+)">([^<]*)</option>')


TAB_TITLES = {
    "transactions": "Pervedimai",
    "sales": "Fondų pardavimai",
    "switches": "Fondų keitimai",
    "accounts": "Sąskaitos",
}


@pytest.mark.parametrize("tab", TABS, ids=lambda tab: tab.name)
@pytest.mark.parametrize(
    "headers, whole",
    [({}, True), ({"HX-Request": "true"}, False)],
    ids=["page", "fragment"],
)
def test_a_tab_is_the_whole_paper_page_unless_htmx_asks(
    client_logged, tab, headers, whole
):
    content = client_logged.get(tab.url, headers=headers).content.decode()

    assert f"<title>Pervedimai | {TAB_TITLES[tab.name]}</title>" in content
    assert paper_page_parts(content) == dict.fromkeys(PAPER_PARTS, whole)


# each move out of an owner of its own, so a read per owner grows with the rows
A_MOVE_OUT_OF = {
    "transactions": lambda i: TransactionFactory(
        from_account=AccountFactory(title=f"F{i}")
    ),
    "sales": lambda i: SavingCloseFactory(
        from_account=SavingTypeFactory(title=f"F{i}", closed=1999)
    ),
    "switches": lambda i: SavingChangeFactory(
        from_account=SavingTypeFactory(title=f"F{i}", closed=1999)
    ),
    "accounts": lambda i: (
        AccountFactory(title=f"F{i}"),
        AccountFactory(title=f"C{i}", closed=1998),
    ),
}


@pytest.mark.parametrize("tab", TABS, ids=lambda tab: tab.name)
def test_tab_query_count_does_not_grow_with_the_rows(client_logged, tab):
    a_move_out_of = A_MOVE_OUT_OF[tab.name]

    def tab_queries():
        return count_queries(lambda: tab_fragment(client_logged, tab.url))

    for i in range(2):
        a_move_out_of(i)
    two = tab_queries()

    for i in range(2, 6):
        a_move_out_of(i)
    six = tab_queries()

    assert six == two


def _transactions(second_user):
    move = partial(
        TransactionFactory, price=200, to_account=AccountFactory(title="Account2")
    )
    move(date=date(1999, 1, 5), from_account=AccountFactory(title="A"))
    move(
        date=date(1999, 3, 9), price=100_000_000, from_account=AccountFactory(title="B")
    )
    move(date=date(1999, 3, 2), from_account=AccountFactory(title="C"))
    _foreign_move(KINDS["transaction"], second_user.journal)


def _fund_moves(second_user):
    bank = AccountFactory(title="Bank")
    sold = SavingTypeFactory(title="Sold", closed=1999)
    tied = SavingTypeFactory(title="Tied", closed=1999)
    early = SavingTypeFactory(title="Early", closed=1999)
    later = SavingTypeFactory(title="Later", closed=2000)
    other = SavingTypeFactory(title="Other")
    sale = partial(SavingCloseFactory, to_account=bank, price=100_000_000, fee=100_000)
    switch = partial(SavingChangeFactory, to_account=other, price=10, fee=2)

    sale(from_account=sold, date=date(1999, 6, 1))
    switch(from_account=sold, date=date(1999, 4, 1))
    sale(from_account=tied, date=date(1999, 3, 1))
    switch(from_account=tied, date=date(1999, 3, 1))
    sale(from_account=early, date=date(1999, 1, 1), fee=0)
    switch(from_account=early, date=date(1999, 2, 1), fee=0)
    sale(from_account=later, date=date(2000, 1, 1))
    switch(from_account=later, date=date(2000, 1, 1))
    _foreign_move(KINDS["sale"], second_user.journal)
    _foreign_move(KINDS["switch"], second_user.journal)


# a closed owner's mark, read beside its name as ` [mark]`
CLOSED = " [Uždaryta]"
MARK = re.compile(rf" <span {hook('main__mark')}>([^<]*)</span>")
# the date in a row's Lead cell, the edit link's text, up to the end of the cell
DATE = lead_text("main__date")
MOVE_ROW = (
    r'<tr [^>]*class="([^"]*)">'
    rf"\s*{DATE}"
    rf"\s*<td {hook('main__name')}>(.*?)</td>"
    rf"\s*<td {hook('main__name')}>(.*?)</td>"
    rf"\s*{FILLED_FIGURE}([^<]*)</td>"
)
FUND_MOVE_ROW = (
    MOVE_ROW
    + r"\s*"
    + element("td", "main__figure", "main__fold")
    + r' class="[^"]*" data-cell="([^"]*)">([^<]*)</td>'
)
FEES = [(("main__fold",), "Mokesčiai")]


def move_rows(row, content):
    """Each row's cells, its first the month divider it carries or \"\"."""
    return [
        (
            divider(classes),
            day,
            MARK.sub(r" [\1]", from_name),
            MARK.sub(r" [\1]", to_name),
            *rest,
        )
        for classes, day, from_name, to_name, *rest in re.findall(
            row, flat_figure_cells(content)
        )
    ]


def _head(from_header, to_header, fees=()):
    return [
        ((), "Data"),
        (("main__name",), from_header),
        (("main__name",), to_header),
        ((), "Suma"),
        *fees,
        BIN_HEAD,
    ]


@pytest.mark.parametrize(
    "scene, url_name, head, row, rows, boxed",
    [
        pytest.param(
            _transactions,
            "transactions:tab_transactions",
            _head("Iš sąskaitos", "Į sąskaitą"),
            MOVE_ROW,
            [
                ("", "1999-03-09", "B", "Account2", "1.000.000,00"),
                ("", "1999-03-02", "C", "Account2", "2,00"),
                ("table-group-divider", "1999-01-05", "A", "Account2", "2,00"),
            ],
            True,
            id="transactions",
        ),
        pytest.param(
            _fund_moves,
            "transactions:tab_sales",
            _head("Iš fondo", "Į sąskaitą", FEES),
            FUND_MOVE_ROW,
            [
                ("", "1999-06-01", f"Sold{CLOSED}", "Bank", "1.000.000,00")
                + ("", "1.000,00"),
                ("table-group-divider", "1999-03-01", f"Tied{CLOSED}", "Bank")
                + ("1.000.000,00", "", "1.000,00"),
                ("table-group-divider", "1999-01-01", "Early", "Bank")
                + ("1.000.000,00", "empty", NOTHING),
            ],
            False,
            id="sales",
        ),
        pytest.param(
            _fund_moves,
            "transactions:tab_switches",
            _head("Iš fondo", "Į fondą", FEES),
            FUND_MOVE_ROW,
            [
                ("", "1999-04-01", "Sold", "Other", "0,10", "", "0,02"),
                ("table-group-divider", "1999-03-01", f"Tied{CLOSED}", "Other")
                + ("0,10", "", "0,02"),
                ("table-group-divider", "1999-02-01", f"Early{CLOSED}", "Other")
                + ("0,10", "empty", NOTHING),
            ],
            False,
            id="switches",
        ),
    ],
)
def test_a_move_tab_lists_the_years_moves_newest_first_marking_the_close(
    main_user, client_logged, second_user, scene, url_name, head, row, rows, boxed
):
    select_year(main_user, 1999)
    scene(second_user)

    content = tab_fragment(client_logged, reverse(url_name))

    table = element("table", "main", "striped", "hover", "sticky-table")
    box = element("div", "table-responsive")
    assert (
        bool(re.search(table, content)),
        bool(re.search(rf"{box}[^>]*>\s*{table}", content)),
        head_cells(content),
        move_rows(row, content),
    ) == (True, boxed, head, rows)


TAB_ACCOUNTS = "/transactions/accounts/"
HEADER = [(("main__name",), "Sąskaita")]


def _open(*titles):
    return [(title, False, "") for title in titles]


def _struck(title, year):
    return (title, True, f"uždaryta {year}")


def _accounts_tab(content):
    return closed_fold(content, "Uždarytos sąskaitos")


# (title, order, closed) of each of the user's accounts
ACCOUNTS = [
    ("Zeta", 1, None),
    ("Beta", 2, 2024),
    ("Alpha", 2, None),
    ("Edge", 3, 2022),
    ("Old", 1, 2021),
    ("Young", 1, 2019),
    ("Ancient", 3, 2021),
]


@pytest.mark.parametrize(
    "year, accounts, parts",
    [
        pytest.param(
            2022,
            ACCOUNTS,
            [
                ("", HEADER, _open("Zeta", "Alpha", "Beta", "Edge")),
                FOLD_SWITCH,
                (
                    FOLDED,
                    HEADER,
                    [
                        _struck("Young", 2019),
                        _struck("Ancient", 2021),
                        _struck("Old", 2021),
                    ],
                ),
            ],
            id="closed_before",
        ),
        pytest.param(
            2019,
            ACCOUNTS,
            [
                (
                    "",
                    HEADER,
                    _open("Old", "Young", "Zeta", "Alpha", "Beta", "Ancient", "Edge"),
                )
            ],
            id="none_closed_before",
        ),
        pytest.param(
            1999,
            [("Old", 1, 1998)],
            [
                "1999 metais įrašų nėra.",
                FOLD_SWITCH,
                (
                    FOLDED,
                    HEADER,
                    [_struck("Old", 1998)],
                ),
            ],
            id="none_open",
        ),
    ],
)
def test_the_accounts_tab_draws_the_open_or_the_notice_then_folds_the_closed(
    client_logged, main_user, second_user, year, accounts, parts
):
    main_user.year = year
    main_user.save()
    for title, order, closed in accounts:
        AccountFactory(title=title, order=order, closed=closed)
    AccountFactory(title="Foreign", order=1, journal=second_user.journal)

    content = client_logged.get(TAB_ACCOUNTS).content.decode()

    assert _accounts_tab(content) == parts


# each row's tab, what builds it, and the forms its acts open
ROW_FORMS = {
    **{
        name: (
            kind.tab_url,
            kind.factory,
            lead_cell_forms(kind.update_url, kind.delete_url),
        )
        for name, kind in KINDS.items()
    },
    "account": (
        "transactions:tab_accounts",
        AccountFactory,
        lead_cell_forms("accounts:update"),
    ),
    "closed_account": (
        "transactions:tab_accounts",
        partial(AccountFactory, closed=1998),
        lead_cell_forms("accounts:update"),
    ),
}


@pytest.mark.parametrize(
    "tab_url, factory, forms", ROW_FORMS.values(), ids=ROW_FORMS.keys()
)
def test_a_rows_acts_open_its_own_forms(client_logged, tab_url, factory, forms):
    record = factory()

    content = tab_fragment(client_logged, reverse(tab_url))

    assert acts_both_ways(content) == both_ways(forms(record.pk))


@by_kind
def test_a_tab_on_an_empty_year_draws_the_paper_notice(client_logged, main_user, kind):
    main_user.year = 1999
    main_user.save()
    kind.factory(date=date(2000, 1, 1))

    content = tab_fragment(client_logged, reverse(kind.tab_url))

    assert re.search(
        rf"<div {hook('alert')}>\s*1999 metais įrašų nėra.\s*</div>", content
    )


def test_quick_add_offers_its_pill(client_logged):
    content = client_logged.get(reverse("transactions:index")).content.decode()

    assert quick_add_pills(content) == [
        ("button", "transactions", 'hx-get="/transactions/new/"', "Pridėti pervedimą"),
        ("button", "sales", 'hx-get="/savings_close/new/"', "Pridėti pardavimą"),
        ("button", "switches", 'hx-get="/savings_change/new/"', "Pridėti keitimą"),
        ("button", "accounts", 'hx-get="/accounts/new/"', "Pridėti sąskaitą"),
    ]


def test_nav_offers_every_tab(client_logged):
    content = client_logged.get(reverse("transactions:index")).content.decode()

    assert nav_tabs(content) == [
        ("transactions", "/transactions/", "Pervedimai"),
        ("sales", "/transactions/sales/", "Fondų pardavimai"),
        ("switches", "/transactions/switches/", "Fondų keitimai"),
        ("accounts", "/transactions/accounts/", "Sąskaitos"),
    ]


def _post_data(a_from, a_to, **fields):
    return {
        "date": "1999-01-01",
        "price": "0.01",
        "from_account": a_from.pk,
        "to_account": a_to.pk,
    } | fields


def _move_form_data(move):
    return _post_data(move.from_account, move.to_account)


SAVES = [
    pytest.param(lambda kind, move: reverse(kind.new_url), _move_form_data, id="new"),
    pytest.param(
        lambda kind, move: reverse(kind.update_url, kwargs={"pk": move.pk}),
        _move_form_data,
        id="update",
    ),
]
DELETE = pytest.param(
    lambda kind, move: reverse(kind.delete_url, kwargs={"pk": move.pk}),
    lambda move: {},
    id="delete",
)


@by_kind
@pytest.mark.parametrize("url_of, data_of", [*SAVES, DELETE])
def test_a_move_form_fires_reload(client_logged, kind, url_of, data_of):
    move = kind.factory()

    response = client_logged.post(
        url_of(kind, move), data_of(move), headers={"HX-Request": "true"}
    )

    assert json.loads(response.headers.get("HX-Trigger", "null")) == {"reload": {}}


# a delete answers 204 either way
@by_kind
@pytest.mark.parametrize("url_of, data_of", SAVES)
def test_a_move_save_without_htmx_lands_on_its_tab(
    client_logged, kind, url_of, data_of
):
    move = kind.factory()

    response = client_logged.post(url_of(kind, move), data_of(move))

    assert response.url == reverse(kind.tab_url)


@by_kind
@time_machine.travel("2000-01-01")
def test_load_form(client_logged, kind):
    url = reverse(kind.new_url)
    response = client_logged.get(url)
    actual = response.content.decode("utf-8")

    assert '<input type="text" name="date" value="1999-01-01"' in actual


@by_kind
@pytest.mark.parametrize(
    "url_of",
    [
        pytest.param(lambda kind: reverse(kind.new_url), id="new"),
        pytest.param(
            lambda kind: reverse(kind.update_url, kwargs={"pk": kind.factory().pk}),
            id="update",
        ),
    ],
)
def test_a_form_posts_to_its_own_url_under_the_kinds_title(client_logged, kind, url_of):
    url = url_of(kind)

    actual = client_logged.get(url).content.decode("utf-8")

    assert form_posts_to(actual, "generic-form") == url
    assert re.findall(rf"<h5 {hook('modal-title')}>([^<]*)</h5>", actual) == [
        kind.modal_title
    ]


def _post_new(client_logged, kind, **extra):
    a_from = kind.from_factory(title="From")
    a_to = kind.to_factory(title="To")
    client_logged.post(reverse(kind.new_url), _post_data(a_from, a_to, **extra))

    return kind.model.objects.get(), a_from, a_to


def _assert_saved(actual, a_from, a_to):
    assert actual.date == date(1999, 1, 1)
    assert actual.price == 1
    assert actual.from_account == a_from
    assert actual.to_account == a_to


# a Transaction has no Fee; a fund move's posted Fee is stored in cents
by_fee = pytest.mark.parametrize(
    "kind, posted, fee",
    [
        pytest.param(KINDS["transaction"], {}, {}, id="transaction"),
        pytest.param(KINDS["sale"], {"fee": "0.01"}, {"fee": 1}, id="sale"),
        pytest.param(KINDS["switch"], {"fee": "0.01"}, {"fee": 1}, id="switch"),
    ],
)


@by_fee
def test_save(client_logged, kind, posted, fee):
    actual, a_from, a_to = _post_new(client_logged, kind, **posted)

    _assert_saved(actual, a_from, a_to)
    assert model_to_dict(actual, fields=fee) == fee


@by_kind
def test_save_invalid_data(client_logged, kind):
    data = {
        "date": "x",
        "price": "x",
        "from_account": 0,
        "to_account": 0,
    }

    response = client_logged.post(reverse(kind.new_url), data)
    actual = response.content.decode("utf-8")

    assert (kind.model.objects.count(), field_errors(actual)) == (
        0,
        [
            ("date", "Įveskite tinkamą datą."),
            ("from_account", INVALID_CHOICE),
            ("to_account", INVALID_CHOICE),
            ("price", "Įveskite skaičių."),
        ],
    )


def test_a_closed_accounts_title_is_drawn_as_text(client_logged):
    data = {
        "date": "2000-03-01",
        "price": "1",
        "from_account": AccountFactory(title="<b>Kasa</b>", closed=1999).pk,
        "to_account": AccountFactory(title="To").pk,
    }

    response = client_logged.post(reverse("transactions:new"), data)

    assert field_errors(response.content.decode()) == [
        ("date", account_closed("&lt;b&gt;Kasa&lt;/b&gt;", 1999))
    ]


UNPICKED = (PICK, False)
# (label, selected) of each option of each select a form draws
SELECT = re.compile(r'<select name="(\w+)"[^>]*>(.*?)</select>', re.S)


def _selects(content):
    return {
        name: [(label, bool(selected)) for _, selected, label in OPTIONS.findall(body)]
        for name, body in SELECT.findall(content)
    }


# the From and the To a transaction or a switch moves between, both on its From list
TO_IS_AN_ACCOUNT_TOO = [UNPICKED, ("From", True), ("To", False)]


@pytest.mark.parametrize(
    "kind, kwargs, fees, from_options",
    [
        pytest.param(
            KINDS["transaction"],
            {"price": 1},
            {},
            TO_IS_AN_ACCOUNT_TOO,
            id="transaction",
        ),
        pytest.param(
            KINDS["sale"],
            {"price": 1, "fee": 1},
            {"fee": "0.01"},
            [UNPICKED, ("From", True)],
            id="sale",
        ),
        pytest.param(
            KINDS["switch"],
            {"price": 1, "fee": 1},
            {"fee": "0.01"},
            TO_IS_AN_ACCOUNT_TOO,
            id="switch",
        ),
    ],
)
def test_load_update_form(client_logged, kind, kwargs, fees, from_options):
    obj = kind.factory(
        date=date(1999, 1, 3),
        from_account=kind.from_factory(title="From"),
        to_account=kind.to_factory(title="To"),
        **kwargs,
    )

    url = reverse(kind.update_url, kwargs={"pk": obj.pk})
    response = client_logged.get(url)
    actual = response.content.decode("utf-8")

    assert (
        {name: field_value(actual, name) for name in ("date", "price", *fees)},
        _selects(actual),
        re.findall(r"<button[^>]*>\s*([^<]*?)\s*</button>", actual),
    ) == (
        {"date": "1999-01-03", "price": "0.01", **fees},
        {"from_account": from_options, "to_account": [UNPICKED, ("To", True)]},
        ["", "Uždaryti", "Atnaujinti ir uždaryti"],
    )


@pytest.mark.parametrize(
    "kind, extra",
    [
        pytest.param(KINDS["transaction"], {"price": "150"}, id="transaction"),
        pytest.param(
            KINDS["switch"],
            {"price": "0.01", "fee": "0.01"},
            id="switch",
        ),
    ],
)
def test_update_switch_accounts(client_logged, kind, extra):
    obj = kind.factory()
    old_from, old_to = obj.from_account_id, obj.to_account_id

    data = _post_data(obj.to_account, obj.from_account, date="1999-12-31", **extra)
    url = reverse(kind.update_url, kwargs={"pk": obj.pk})
    client_logged.post(url, data)
    actual = kind.model.objects.get(pk=obj.pk)

    assert actual.from_account_id == old_to
    assert actual.to_account_id == old_from


def _foreign_move(kind, journal):
    return kind.factory(
        to_account=kind.to_factory(journal=journal, title="a1"),
        from_account=kind.from_factory(journal=journal, title="a2"),
        price=666,
    )


@by_kind
@pytest.mark.parametrize(
    "url_name_of, send",
    [
        pytest.param(lambda kind: kind.update_url, Client.get, id="update"),
        pytest.param(lambda kind: kind.delete_url, Client.get, id="delete"),
        pytest.param(lambda kind: kind.delete_url, Client.post, id="delete_posted"),
    ],
)
def test_other_journal_form_not_found(
    client_logged, second_user, kind, url_name_of, send
):
    obj = _foreign_move(kind, second_user.journal)

    response = send(client_logged, reverse(url_name_of(kind), kwargs={"pk": obj.pk}))

    assert (response.status_code, kind.model.objects.count()) == (404, 1)


@by_kind
def test_delete_load_form(client_logged, kind):
    p = kind.factory(
        date=date(1999, 1, 3),
        price=200,
        from_account=kind.from_factory(title="From"),
        to_account=kind.to_factory(title="To"),
    )

    url = reverse(kind.delete_url, kwargs={"pk": p.pk})
    response = client_logged.get(url)
    actual = response.content.decode("utf-8")

    assert form_posts_to(actual, "delete-form") == url
    assert (
        re.findall(rf"<h5 {hook('modal-title')}>([^<]*)</h5>", actual),
        delete_question(actual),
    ) == (["Trint pervedimą"], ["1999-01-03 From -&gt; To: 2,00"])


@by_kind
def test_delete(client_logged, kind):
    p = kind.factory()

    url = reverse(kind.delete_url, kwargs={"pk": p.pk})
    client_logged.post(url, follow=True)

    assert kind.model.objects.count() == 0


# the row the list it lands on draws: its date and both ends
LISTED = re.compile(
    rf"{DATE}\s*"
    rf"<td {hook('main__name')}>([^<]*)</td>\s*"
    rf"<td {hook('main__name')}>([^<]*)</td>"
)


def _post_update(client, kind, posted_date, **posted):
    """A Move from From to To updated to `posted_date`, and the response."""
    obj = kind.factory(
        from_account=kind.from_factory(title="From"),
        to_account=kind.to_factory(title="To"),
    )
    data = _post_data(obj.from_account, obj.to_account, date=posted_date, **posted)

    url = reverse(kind.update_url, kwargs={"pk": obj.pk})
    return client.post(url, data, follow=True)


@by_fee
@pytest.mark.parametrize("posted_date", ["1999-12-31", "2010-12-31"])
def test_an_updated_move_stores_what_was_posted(
    client_logged, kind, posted, fee, posted_date
):
    _post_update(client_logged, kind, posted_date, **posted)

    actual = kind.model.objects.get()
    assert (
        actual.date,
        actual.price,
        actual.from_account.title,
        actual.to_account.title,
        model_to_dict(actual, fields=fee),
    ) == (date.fromisoformat(posted_date), 1, "From", "To", fee)


@by_kind
@pytest.mark.parametrize(
    "posted_date, listed",
    [
        pytest.param("1999-12-31", [("1999-12-31", "From", "To")], id="same_year"),
        pytest.param("2010-12-31", [], id="to_another_year"),
    ],
)
def test_an_updated_move_is_listed_only_in_its_year(
    client_logged, kind, posted_date, listed
):
    response = _post_update(client_logged, kind, posted_date)

    assert LISTED.findall(response.content.decode("utf-8")) == listed


def _new_url(kind):
    return reverse(kind.new_url)


def _closed_fund_update_url(kind, later_move=False):
    fund = SavingTypeFactory(closed=1999)
    obj = kind.factory(from_account=fund)
    if later_move:
        kind.factory(from_account=fund, date=date(1999, 6, 1))
    return reverse(kind.update_url, kwargs={"pk": obj.pk})


@by_fund_move
@pytest.mark.parametrize(
    "url_of, checked",
    [
        pytest.param(_new_url, 0, id="new"),
        pytest.param(_closed_fund_update_url, 1, id="update_of_a_closed_fund"),
        pytest.param(
            partial(_closed_fund_update_url, later_move=True),
            0,
            id="update_of_an_earlier_move",
        ),
    ],
)
@time_machine.travel("1999-1-1")
def test_close_checkbox_initial_value(client_logged, kind, url_of, checked):
    response = client_logged.get(url_of(kind))
    actual = response.content.decode("utf-8")

    assert len(CHECKED_BOX.findall(actual)) == checked


@by_fund_move
@pytest.mark.parametrize(
    "closed, close, expect",
    [
        pytest.param(1999, True, 1999, id="closed_stays_closed"),
        pytest.param(None, True, 1999, id="open_closes_in_the_moves_year"),
        pytest.param(1999, False, None, id="unticked_reopens"),
    ],
)
@time_machine.travel("2000-1-1")
def test_update_in_future_checkbox_value(client_logged, kind, closed, close, expect):
    a = SavingTypeFactory(closed=closed)
    obj = kind.factory(from_account=a)

    data = _post_data(
        obj.from_account,
        obj.to_account,
        date=obj.date,
        price=obj.price,
        fee=obj.fee,
        close=close,
    )

    url = reverse(kind.update_url, kwargs={"pk": obj.pk})
    client_logged.post(url, data)
    actual = SavingType.objects.get(pk=a.pk)

    # the fund closes in the move's year, not in the year it is edited
    assert actual.closed == expect


def _delete(client_logged, sell):
    client_logged.post(reverse("transactions:savings_close_delete", args=[sell.pk]))


def _move_to_another_fund(client_logged, sell, other):
    data = _post_data(other, sell.to_account, date=sell.date, price="15")
    url = reverse("transactions:savings_close_update", args=[sell.pk])
    client_logged.post(url, data)


# the grid ends a year after the journal's last savings row; a moved sell keeps 2023
@pytest.mark.parametrize(
    "edit, years_after",
    [
        pytest.param(
            lambda client, sell, other: _delete(client, sell),
            {2020, 2021, 2022, 2023},
            id="delete",
        ),
        pytest.param(
            _move_to_another_fund, {2020, 2021, 2022, 2023, 2024}, id="move_away"
        ),
    ],
)
@time_machine.travel("2024-1-1")
@pytest.mark.syncs
def test_closing_sell_removed_reopens_the_fund(
    client_logged, main_user, edit, years_after
):
    with quiet_build(main_user):
        bank = AccountFactory(title="Bank")
        fund = SavingTypeFactory(title="Fund")
        other = SavingTypeFactory(title="Other")
        SavingFactory(account=bank, saving_type=fund, date=date(2020, 1, 1), price=1000)
        SavingCloseFactory(
            from_account=fund, to_account=bank, date=date(2021, 1, 1), price=100
        )
        SavingFactory(account=bank, saving_type=fund, date=date(2022, 1, 1), price=500)
    data = _post_data(fund, bank, date="2023-01-01", price="15", close="on")
    client_logged.post(reverse("transactions:savings_close_new"), data)
    sell = models.SavingClose.objects.get(date=date(2023, 1, 1))

    edit(client_logged, sell, other)

    assert list(SavingTypeModelService(main_user).items_in(2024)) == [fund, other]
    years = SavingBalance.objects.filter(saving_type=fund).values_list("year")
    assert {year for (year,) in years} == years_after


def test_savings_change_not_show_other_journal_types(client_logged, second_user):
    a_from = SavingTypeFactory()
    SavingTypeFactory(title="Own")
    SavingTypeFactory(title="XXX", journal=second_user.journal)

    data = {
        "date": "1999-01-01",
        "from_account": a_from.pk,
    }
    url = reverse("transactions:savings_change_new")
    response = client_logged.post(url, data, follow=True)
    actual = response.content.decode("utf-8")

    to_account = re.search(r'<select name="to_account".*?</select>', actual, re.DOTALL)
    assert [title for _, title in OPTION.findall(to_account[0])] == ["Own"]


@pytest.mark.parametrize(
    "view_class",
    [views.TabTransactions, views.TabSales, views.TabSwitches, views.TabAccounts],
    ids=["transactions", "sales", "switches", "accounts"],
)
def test_a_user_with_no_year_raises(rf, main_user, view_class):
    main_user.year = None

    with pytest.raises(ValueError, match="has no year"):
        view_for(rf, main_user, view_class).get_queryset()
