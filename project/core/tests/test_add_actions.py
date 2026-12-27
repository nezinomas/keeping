from django.utils import translation

from ..add_actions import ADD_ACTIONS, AddAction
from ..templatetags.quick_add import add_action

# the url args a page's object gives
PAGE_ARGS = {"record": (7, "index")}


def test_each_add_action_is_a_whole_row():
    drawn = {
        key: add_action(key, *PAGE_ARGS.get(key, ()), page=action.page)
        for key, action in ADD_ACTIONS.items()
    }

    # (key, url, the pill's word, the launcher's, the short one, group, opens a page)
    assert [
        (
            key,
            row.url,
            str(row.label),
            str(row.listed),
            str(row.short),
            row.group,
            row.page,
        )
        for key, row in drawn.items()
    ] == [
        (
            "expense",
            "/expenses/new/",
            "Pridėti išlaidas",
            "Išlaidas",
            "Išlaidos",
            "entry",
            False,
        ),
        (
            "drink",
            "/drinks/index/new/",
            "Gertynės",
            "Gėrimą",
            "Gėrimai",
            "entry",
            False,
        ),
        (
            "income",
            "/incomes/new/",
            "Pridėti pajamas",
            "Pajamas",
            "Pajamos",
            "entry",
            False,
        ),
        (
            "transaction",
            "/transactions/new/",
            "Pridėti pervedimą",
            "Pervedimą",
            "Pervedimai",
            "entry",
            False,
        ),
        (
            "saving",
            "/savings/new/",
            "Pridėti taupymą",
            "Taupymą",
            "Taupymas",
            "entry",
            False,
        ),
        ("lend", "/debts/lend/new/", "Paskolinti", "Paskolinti", "", "entry", False),
        (
            "borrow",
            "/debts/borrow/new/",
            "Pasiskolinti",
            "Pasiskolinti",
            "",
            "entry",
            False,
        ),
        (
            "account",
            "/accounts/new/",
            "Pridėti sąskaitą",
            "Sąskaitą",
            "",
            "line",
            False,
        ),
        (
            "income_type",
            "/incomes/type/new/",
            "Pridėti pajamų rūšį",
            "Pajamų rūšį",
            "",
            "line",
            False,
        ),
        (
            "expense_type",
            "/expenses/type/new/",
            "Pridėti išlaidų rūšį",
            "Išlaidų rūšį",
            "",
            "line",
            False,
        ),
        (
            "expense_name",
            "/expenses/name/new/",
            "Pridėti išlaidų pavadinimą",
            "Išlaidų pavadinimą",
            "",
            "line",
            False,
        ),
        (
            "fund",
            "/savings/type/new/",
            "Pridėti fondą",
            "Fondą",
            "",
            "line",
            False,
        ),
        (
            "counter",
            "/counts/type/new/",
            "Pridėti skaitiklį",
            "Skaitiklį",
            "",
            "line",
            False,
        ),
        (
            "import_receipt",
            "/expenses/import/",
            "Importuoti čekį",
            "",
            "",
            "",
            True,
        ),
        (
            "accounts_worth",
            "/bookkeeping/accounts_worth/new/",
            "Sąskaitų faktas",
            "",
            "",
            "",
            False,
        ),
        (
            "savings_worth",
            "/bookkeeping/savings_worth/new/",
            "Fondų faktas",
            "",
            "",
            "",
            False,
        ),
        (
            "pensions_worth",
            "/bookkeeping/pensions_worth/new/",
            "Pensijų faktas",
            "",
            "",
            "",
            False,
        ),
        ("book", "/books/new/", "Pridėti knygą", "", "", "", False),
        (
            "lend_return",
            "/debts/lend/return/new/",
            "Pridėti grąžinimą",
            "",
            "",
            "",
            False,
        ),
        (
            "borrow_return",
            "/debts/borrow/return/new/",
            "Pridėti grąžinimą",
            "",
            "",
            "",
            False,
        ),
        (
            "expenses_plan",
            "/plans/expenses/new/",
            "Pridėti išlaidų planą",
            "",
            "",
            "",
            False,
        ),
        (
            "necessary_plan",
            "/plans/necessary/new/",
            "Pridėti būtinų išlaidų planą",
            "",
            "",
            "",
            False,
        ),
        (
            "incomes_plan",
            "/plans/incomes/new/",
            "Pridėti pajamų planą",
            "",
            "",
            "",
            False,
        ),
        (
            "savings_plan",
            "/plans/savings/new/",
            "Pridėti taupymo planą",
            "",
            "",
            "",
            False,
        ),
        (
            "day_plan",
            "/plans/day/new/",
            "Pridėti dienos planą",
            "",
            "",
            "",
            False,
        ),
        ("copy_plans", "/plans/copy/", "Kopijuoti planus", "", "", "", False),
        (
            "pension",
            "/pensions/new/",
            "Pridėti įmoką",
            "",
            "",
            "",
            False,
        ),
        (
            "pension_fund",
            "/pensions/type/new/",
            "Pridėti II pakopos fondą",
            "",
            "",
            "",
            False,
        ),
        (
            "fund_sale",
            "/savings_close/new/",
            "Pridėti pardavimą",
            "",
            "",
            "",
            False,
        ),
        (
            "fund_switch",
            "/savings_change/new/",
            "Pridėti keitimą",
            "",
            "",
            "",
            False,
        ),
        (
            "record",
            "/counts/7/new/index/",
            "Pridėti įrašą",
            "",
            "",
            "",
            False,
        ),
    ]


def test_an_actions_words_follow_the_readers_language():
    action = ADD_ACTIONS["expense"]

    with translation.override("en"):
        words = [str(action.label), str(action.listed), str(action.short)]

    assert words == ["Add expense", "Expenses", "Expenses"]


def test_a_pages_args_follow_the_rows_own(monkeypatch):
    action = AddAction("counts:new", "Naujas", args=("7",))
    monkeypatch.setitem(ADD_ACTIONS, "sample", action)

    assert add_action("sample", "8", page=False).url == "/counts/7/new/8/"
