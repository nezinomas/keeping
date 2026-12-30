import re
from datetime import date

import pytest
import time_machine
from django.test import Client
from django.urls import resolve, reverse

from ....accounts.tests.factories import AccountFactory
from ....bookkeeping.tests.helper import quiet_build
from ....core.tests.utils import (
    BIN_HEAD,
    INVALID_CHOICE,
    PAPER_PARTS,
    REQUIRED,
    TOO_SHORT_OF_3,
    acts_both_ways,
    at_least,
    both_ways,
    count_queries,
    field_errors,
    form_posts_to,
    head_cells,
    hook,
    nav_tabs,
    paper_page_parts,
    quick_add_pills,
    select_year,
    tab_fragment,
)
from ...models import Debt
from ..helpers import (
    BORROW,
    DEBT_FACTORIES,
    DEBT_TYPES,
    FIGURE,
    FOLDED_FIGURE,
    LEND,
    RETURN_FACTORIES,
    RETURN_TAB_PATHS,
    TAB_PATHS,
    figure_cells,
    lead_dates,
    names,
)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("quiet_syncs")]

TAB_ROWS = [
    pytest.param(TAB_PATHS[LEND], DEBT_FACTORIES[LEND], "Paskolinta", id="lend"),
    pytest.param(
        RETURN_TAB_PATHS[LEND], RETURN_FACTORIES[LEND], "Grąžino", id="lend_returns"
    ),
    pytest.param(
        TAB_PATHS[BORROW], DEBT_FACTORIES[BORROW], "Pasiskolinta", id="borrow"
    ),
    pytest.param(
        RETURN_TAB_PATHS[BORROW],
        RETURN_FACTORIES[BORROW],
        "Grąžinau",
        id="borrow_returns",
    ),
]

SUBNAV = [(row.id, row.values[0], row.values[2]) for row in TAB_ROWS]


def test_debts_index_not_logged(client):
    url = reverse("debts:index")
    response = client.get(url)

    assert (response.status_code, response.url) == (302, f"/login/?next={url}")


@pytest.mark.parametrize(
    "path, title",
    [pytest.param(path, title, id=name) for name, path, title in SUBNAV],
)
@pytest.mark.parametrize(
    "headers, whole",
    [({}, True), ({"HX-Request": "true"}, False)],
    ids=["page", "fragment"],
)
def test_a_tab_is_the_whole_paper_page_unless_htmx_asks(
    client_logged, path, title, headers, whole
):
    response = client_logged.get(path, headers=headers)
    content = response.content.decode()

    assert (
        re.findall(r"<title>([^<]*)</title>", content),
        paper_page_parts(content),
        nav_tabs(content),
    ) == (
        [f"Skolos | {title}"],
        dict.fromkeys(PAPER_PARTS, whole),
        SUBNAV if whole else [],
    )


FOLDED = ("main__fold",)
DEBT_HEADS = [
    (FOLDED, "Suma"),
    (FOLDED, "Grąžinta"),
    ((), "Liko"),
]
RETURN_HEADS = [((), "Suma")]
TAIL_HEADS = [
    (FOLDED, "Sąskaita"),
    (FOLDED, "Pastaba"),
]
TAIL_CELLS = re.compile(
    rf"<td {hook('main__fold')}>([^<]*)</td>\s*<td {hook('main__fold')}>([^<]*)</td>"
)
OTHER_PARTY = {LEND: "Paskolos gavėjas", BORROW: "Paskolos davėjas"}
OTHER_TYPE = {LEND: BORROW, BORROW: LEND}


def _a_debt(factory, name, account):
    factory(
        name=name,
        date=date(1999, 1, 3),
        price=777_777,
        returned=543_210,
        account=account,
        remark="The year's record",
    )


def _a_return(factory, name, account):
    factory(
        date=date(1999, 1, 3),
        price=543_210,
        debt__name=name,
        account=account,
        remark="The year's record",
    )


@pytest.mark.parametrize(
    "paths, factory_table, build, heads, figures",
    [
        pytest.param(
            TAB_PATHS,
            DEBT_FACTORIES,
            _a_debt,
            DEBT_HEADS,
            [
                (FOLDED_FIGURE, "", "7.777,77"),
                (FOLDED_FIGURE, "", "5.432,10"),
                (FIGURE, "", "2.345,67"),
            ],
            id="debts",
        ),
        pytest.param(
            RETURN_TAB_PATHS,
            RETURN_FACTORIES,
            _a_return,
            RETURN_HEADS,
            [(FIGURE, "", "5.432,10")],
            id="returns",
        ),
    ],
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_a_tab_draws_its_own_records_under_its_columns(
    client_logged, main_user, debt_type, paths, factory_table, build, heads, figures
):
    select_year(main_user, 1999)
    account = AccountFactory(title="Kasa")
    # both named: Faker cannot promise two different names
    build(factory_table[debt_type], "Own name", account)
    build(factory_table[OTHER_TYPE[debt_type]], "Other name", account)

    content = client_logged.get(paths[debt_type]).content.decode("utf-8")

    assert (
        head_cells(content),
        lead_dates(content),
        names(content),
        figure_cells(content),
        TAIL_CELLS.findall(content),
        "Other name" in content,
    ) == (
        [
            ((), "Data"),
            (("main__name",), OTHER_PARTY[debt_type]),
            *heads,
            *TAIL_HEADS,
            BIN_HEAD,
        ],
        ["1999-01-03"],
        ["Own name"],
        figures,
        [("Kasa", "The year&#x27;s record")],
        False,
    )


def _debts_of_three_years(factory):
    factory(name="Carried", date=date(1998, 6, 1))
    factory(name="Settled", date=date(1998, 6, 1), closed=True)
    factory(name="Current", date=date(1999, 6, 1))
    factory(name="Later", date=date(2000, 6, 1))


def _returns_of_three_years(factory):
    # each Debt a year before its Return: a Return is listed by its own year
    for year, name in [(1998, "Before"), (1999, "Current"), (2000, "Later")]:
        factory(date=date(year, 6, 1), debt__date=date(year - 1, 6, 1), debt__name=name)


@pytest.mark.parametrize(
    "paths, factory_table, build, shown",
    [
        pytest.param(
            TAB_PATHS,
            DEBT_FACTORIES,
            _debts_of_three_years,
            ["Carried", "Current"],
            id="debts",
        ),
        pytest.param(
            RETURN_TAB_PATHS,
            RETURN_FACTORIES,
            _returns_of_three_years,
            ["Current"],
            id="returns",
        ),
    ],
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_a_tab_lists_its_year_and_the_open_debts_before_it(
    client_logged, debt_type, paths, factory_table, build, shown
):
    build(factory_table[debt_type])

    content = client_logged.get(paths[debt_type]).content.decode("utf-8")

    assert sorted(names(content)) == shown


@pytest.mark.parametrize(
    "path, factory", [pytest.param(*row.values[:2], id=row.id) for row in TAB_ROWS]
)
def test_a_tab_query_count_does_not_grow_with_the_rows(
    main_user, client_logged, path, factory
):
    # each Return gets its own Debt, so the rows' Debt reads grow too
    def tab_queries():
        return count_queries(lambda: tab_fragment(client_logged, path))

    with quiet_build(main_user):
        factory.create_batch(2)
    two = tab_queries()

    with quiet_build(main_user):
        factory.create_batch(4)
    six = tab_queries()

    assert six == two


@pytest.mark.parametrize(
    "path, other_factory",
    [
        pytest.param(TAB_PATHS[LEND], DEBT_FACTORIES[BORROW], id="lend"),
        pytest.param(
            RETURN_TAB_PATHS[LEND], RETURN_FACTORIES[BORROW], id="lend_returns"
        ),
        pytest.param(TAB_PATHS[BORROW], DEBT_FACTORIES[LEND], id="borrow"),
        pytest.param(
            RETURN_TAB_PATHS[BORROW], RETURN_FACTORIES[LEND], id="borrow_returns"
        ),
    ],
)
def test_a_tab_with_no_records_of_its_own_says_so(
    client_logged, main_user, path, other_factory
):
    main_user.year = 1999
    main_user.save()
    other_factory(price=666, date=date(1999, 6, 1))

    content = client_logged.get(path).content.decode("utf-8")

    assert re.search(
        rf"<div {hook('alert')}>\s*1999 metais įrašų nėra\.\s*</div>", content
    )


@pytest.mark.parametrize(
    "path, factory, debt_type, update, delete",
    [
        pytest.param(
            TAB_PATHS[LEND],
            DEBT_FACTORIES[LEND],
            LEND,
            "debts:update",
            "debts:delete",
            id="lend",
        ),
        pytest.param(
            RETURN_TAB_PATHS[LEND],
            RETURN_FACTORIES[LEND],
            LEND,
            "debts:return_update",
            "debts:return_delete",
            id="lend_returns",
        ),
        pytest.param(
            TAB_PATHS[BORROW],
            DEBT_FACTORIES[BORROW],
            BORROW,
            "debts:update",
            "debts:delete",
            id="borrow",
        ),
        # a Closed Debt's row opens its forms on the Debts tab; its Return's does not
        # (test_a_closed_debts_return_row_opens_nothing)
        pytest.param(
            TAB_PATHS[LEND],
            lambda: DEBT_FACTORIES[LEND](closed=True),
            LEND,
            "debts:update",
            "debts:delete",
            id="closed_lend",
        ),
        pytest.param(
            RETURN_TAB_PATHS[BORROW],
            RETURN_FACTORIES[BORROW],
            BORROW,
            "debts:return_update",
            "debts:return_delete",
            id="borrow_returns",
        ),
    ],
)
def test_a_tab_rows_date_and_bin_open_its_edit_and_delete_forms(
    client_logged, path, factory, debt_type, update, delete
):
    obj = factory()

    content = client_logged.get(path).content.decode("utf-8")

    kwargs = {"pk": obj.pk, "debt_type": debt_type}
    rows = [
        (
            reverse(update, kwargs=kwargs),
            [
                (reverse(update, kwargs=kwargs), "Redaguoti"),
                (reverse(delete, kwargs=kwargs), "Trinti"),
            ],
        )
    ]
    # the row's acts, every control it draws, each in its own cell
    assert acts_both_ways(content) == both_ways(rows)


def test_quick_add_offers_a_pill_per_tab(client_logged):
    content = client_logged.get(TAB_PATHS[LEND]).content.decode()

    assert quick_add_pills(content) == [
        ("button", "lend", 'hx-get="/debts/lend/new/"', "Paskolinti"),
        (
            "button",
            "lend_returns",
            'hx-get="/debts/lend/return/new/"',
            "Pridėti grąžinimą",
        ),
        ("button", "borrow", 'hx-get="/debts/borrow/new/"', "Pasiskolinti"),
        (
            "button",
            "borrow_returns",
            'hx-get="/debts/borrow/return/new/"',
            "Pridėti grąžinimą",
        ),
    ]


RECORDS = {"debt": DEBT_FACTORIES, "return": RETURN_FACTORIES}
# what an update form holds of a record dated 1999-01-03, 0,01 from Kasa, "Pastaba"
HELD = [
    '<input type="text" name="date" value="1999-01-03"',
    '<input type="text" name="price" value="0.01"',
    r'<option value="\d+" selected>Kasa</option>',
    r'<textarea name="remark"[^>]*>\s*Pastaba</textarea>',
]


def _new_form(record, debt_type):
    url_name = {"debt": "debts:new", "return": "debts:return_new"}[record]
    return reverse(url_name, kwargs={"debt_type": debt_type}), [
        # the user's year, today's month and day
        '<input type="text" name="date" value="1999-02-03"'
    ]


def _update_form(record, debt_type):
    url_name = {"debt": "debts:update", "return": "debts:return_update"}[record]
    obj = RECORDS[record][debt_type](
        date=date(1999, 1, 3),
        price=1,
        account=AccountFactory(title="Kasa"),
        remark="Pastaba",
    )
    return reverse(url_name, kwargs={"pk": obj.pk, "debt_type": debt_type}), HELD


def _delete_form(record, debt_type):
    url_name = {"debt": "debts:delete", "return": "debts:return_delete"}[record]
    debt = DEBT_FACTORIES[debt_type](name="Jonas", date=date(1999, 1, 3), price=100)
    obj = debt
    if record == "return":
        obj = RETURN_FACTORIES[debt_type](debt=debt, date=date(1999, 1, 4), price=50)
    named = {
        ("debt", LEND): "Jonas",
        ("debt", BORROW): "Jonas",
        ("return", LEND): "Grąžino 0.5",
        ("return", BORROW): "Grąžinau 0.5",
    }[record, debt_type]
    return reverse(url_name, kwargs={"pk": obj.pk, "debt_type": debt_type}), [
        rf"Ar tikrai norite ištrinti: <strong>{named}</strong>\?"
    ]


@pytest.mark.parametrize(
    "load, record, form_id, title",
    [
        pytest.param(_new_form, "debt", "generic-form", "Skola", id="debt_new"),
        pytest.param(
            _new_form, "return", "generic-form", "Skolos grąžinimas", id="return_new"
        ),
        pytest.param(_update_form, "debt", "generic-form", "Skola", id="debt_update"),
        pytest.param(
            _update_form,
            "return",
            "generic-form",
            "Skolos grąžinimas",
            id="return_update",
        ),
        pytest.param(
            _delete_form, "debt", "delete-form", "Trinti skolą", id="debt_del"
        ),
        pytest.param(
            _delete_form,
            "return",
            "delete-form",
            "Trinti skolos grąžinimą",
            id="return_delete",
        ),
    ],
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
@time_machine.travel("2000-02-03")
def test_a_form_posts_to_its_own_url_under_its_title_holding_its_record(
    client_logged, main_user, debt_type, load, record, form_id, title
):
    main_user.year = 1999
    main_user.save()
    url, expected = load(record, debt_type)

    content = client_logged.get(url).content.decode("utf-8")

    assert form_posts_to(content, form_id) == url
    assert (
        re.findall(rf"<h5 {hook('modal-title')}>([^<]*)</h5>", content),
        [pattern for pattern in expected if not re.search(pattern, content)],
    ) == ([title], [])


@pytest.mark.parametrize(
    "url_name, data, errors",
    [
        pytest.param(
            "debts:new",
            {"date": "x", "name": "A", "price": "0"},
            [
                ("date", "Įveskite tinkamą datą."),
                ("account", REQUIRED),
                ("name", TOO_SHORT_OF_3.format(1)),
                ("price", at_least("0.01")),
            ],
            id="debt",
        ),
        pytest.param(
            "debts:return_new",
            {"debt": "A", "price": "0"},
            [
                ("date", REQUIRED),
                ("account", REQUIRED),
                ("debt", INVALID_CHOICE),
                ("price", at_least("0.01")),
            ],
            id="return",
        ),
    ],
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_a_new_form_with_invalid_data_names_each_error(
    client_logged, debt_type, url_name, data, errors
):
    url = reverse(url_name, kwargs={"debt_type": debt_type})
    response = client_logged.post(url, data)

    assert field_errors(response.content.decode()) == errors


@pytest.mark.parametrize(
    "record, url_name",
    [
        pytest.param("debt", "debts:delete", id="debt"),
        pytest.param("return", "debts:return_delete", id="return"),
    ],
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_a_delete_removes_the_record(client_logged, debt_type, record, url_name):
    obj = RECORDS[record][debt_type]()

    url = reverse(url_name, kwargs={"pk": obj.pk, "debt_type": debt_type})
    client_logged.post(url)

    assert not type(obj).objects.filter(pk=obj.pk).exists()


def _other_journals_account(second_user):
    # a title of its own, or AccountFactory gets the first journal's account back
    return AccountFactory(journal=second_user.journal, title="a2")


def _other_journals_debt(debt_type, second_user):
    account = _other_journals_account(second_user)
    debt = DEBT_FACTORIES[debt_type](
        name="yyy", price=666, journal=second_user.journal, account=account
    )
    return debt, {
        "name": "zzz",
        "price": "1",
        "date": "1999-12-31",
        "account": account.pk,
    }


def _other_journals_return(debt_type, second_user):
    account = _other_journals_account(second_user)
    debt = DEBT_FACTORIES[debt_type](account=account, journal=second_user.journal)
    obj = RETURN_FACTORIES[debt_type](debt=debt, account=account, price=666)
    return obj, {
        "date": "1999-1-2",
        "price": "1",
        "account": account.pk,
        "debt": debt.pk,
    }


def _closed_debts_return(debt_type, _second_user):
    debt = DEBT_FACTORIES[debt_type](closed=True)
    obj = RETURN_FACTORIES[debt_type](debt=debt, price=666)
    return obj, {
        "date": "1999-1-2",
        "price": "1",
        "account": obj.account.pk,
        "debt": debt.pk,
    }


DEBT_SENDS = [
    ("debts:update", Client.get, "update_get"),
    ("debts:update", Client.post, "update_post"),
    ("debts:delete", Client.get, "delete_get"),
    ("debts:delete", Client.post, "delete_post"),
]
RETURN_SENDS = [
    ("debts:return_update", Client.get, "update_get"),
    ("debts:return_update", Client.post, "update_post"),
    ("debts:return_delete", Client.get, "delete_get"),
    ("debts:return_delete", Client.post, "delete_post"),
]


@pytest.mark.parametrize(
    "build, url_name, send",
    [
        *(
            pytest.param(_other_journals_debt, url_name, send, id=f"debt_{id_}")
            for url_name, send, id_ in DEBT_SENDS
        ),
        *(
            pytest.param(_other_journals_return, url_name, send, id=f"return_{id_}")
            for url_name, send, id_ in RETURN_SENDS
        ),
        *(
            pytest.param(_closed_debts_return, url_name, send, id=f"closed_{id_}")
            for url_name, send, id_ in RETURN_SENDS
        ),
    ],
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_a_record_out_of_reach_is_404(
    client_logged, second_user, debt_type, build, url_name, send
):
    obj, data = build(debt_type, second_user)

    url = reverse(url_name, kwargs={"pk": obj.pk, "debt_type": debt_type})
    response = send(client_logged, url, data)

    assert response.status_code == 404
    assert type(obj).objects.get(pk=obj.pk).price == 666


@pytest.mark.parametrize(
    "send, path",
    [
        pytest.param(Client.get, "/debts/x/new/", id="new"),
        pytest.param(Client.post, "/debts/x/new/", id="create"),
    ],
)
def test_debts_url_of_an_unknown_type_is_404(client_logged, send, path):
    response = send(client_logged, path, {"name": "Name", "price": "1"})

    assert response.status_code == 404
    assert not Debt.objects.exists()


@pytest.mark.parametrize("debt_type", Debt.DebtType)
def test_debts_url_resolves_the_type_to_the_enum(debt_type):
    match = resolve(reverse("debts:new", kwargs={"debt_type": debt_type.value}))

    assert type(match.kwargs["debt_type"]) is Debt.DebtType
    assert match.kwargs["debt_type"] == debt_type
