import json
import re

import pytest
from django.conf import settings
from django.db.models.signals import pre_save
from django.urls import reverse

from ....core.tests.utils import (
    ATTRIBUTE,
    CONTROL,
    OPEN_TAB,
    OPTIONS,
    PAGE_TITLE,
    PAPER_PARTS,
    PAPER_TABLE_HOOKS,
    ROW_ACT,
    element,
    field_value,
    hook,
    hooks_of,
    nav_tabs,
    not_a_choice,
    page_headings,
    paper_page_parts,
    quick_add_pills,
    tab_fragment,
    table_shells,
    too_short,
)
from ....expenses.tests.factories import ExpenseTypeFactory
from ....journals.models import Journal
from ....journals.tests.factories import JournalFactory
from ...models import User
from ..factories import UserFactory
from .utils import delete_url

pytestmark = pytest.mark.django_db


SETTINGS_TABS = [
    ("journal", "/settings/journal/", "Svetainės nustatymai"),
    ("users", "/settings/users/", "Vartotojai"),
]
WHOLE_PAGE = {
    "parts": dict.fromkeys(PAPER_PARTS, True) | {"sticky headers": False},
    "headings": [(("visually-hidden",), "Nustatymai")],
    "tabs": SETTINGS_TABS,
}
# (url, event) of the listener that loads the open Tab again
TAB_RELOAD = re.compile(
    r'<div hx-get="([^"]*)"[^>]*\shx-trigger="(\w+) from:body"[^>]*\sid="tab-reload"'
)
FRAGMENT = {"parts": dict.fromkeys(PAPER_PARTS, False), "headings": [], "tabs": []}


@pytest.mark.parametrize(
    "path, headers, title, drawn, open_tab, reload",
    [
        pytest.param(
            "/settings/",
            {},
            "Svetainės nustatymai",
            WHOLE_PAGE,
            ["journal"],
            ("/settings/journal/", "reloadJournal"),
            id="index",
        ),
        pytest.param(
            "/settings/journal/",
            {},
            "Svetainės nustatymai",
            WHOLE_PAGE,
            ["journal"],
            ("/settings/journal/", "reloadJournal"),
            id="journal",
        ),
        pytest.param(
            "/settings/users/",
            {},
            "Vartotojai",
            WHOLE_PAGE,
            ["users"],
            ("/settings/users/", "reload"),
            id="users",
        ),
        pytest.param(
            "/settings/users/",
            {"HX-Request": "true"},
            "Vartotojai",
            FRAGMENT,
            [],
            ("/settings/users/", "reload"),
            id="fragment",
        ),
    ],
)
def test_a_settings_tab_is_the_whole_paper_page_unless_htmx_asks(
    client_logged, path, headers, title, drawn, open_tab, reload
):
    content = client_logged.get(path, headers=headers).content.decode()

    assert {
        "title": PAGE_TITLE.findall(content),
        "parts": paper_page_parts(content),
        "headings": page_headings(content),
        "tabs": nav_tabs(content),
        "open": OPEN_TAB.findall(content),
        "reload": TAB_RELOAD.findall(content),
    } == {
        "title": [f"Nustatymai | {title}"],
        **drawn,
        "open": open_tab,
        "reload": [reload],
    }


def test_the_invite_is_a_pill_of_the_users_tab(client_logged):
    content = client_logged.get("/settings/").content.decode()

    assert quick_add_pills(content) == [
        ("button", "users", 'hx-get="/invite/"', "Siųsti pakvietimo nuorodą")
    ]


# (classes, text) of each notice
NOTICE = re.compile(rf"{element('div', 'alert')} class=\"([^\"]*)\">([^<]*)</div>")


def test_the_users_tab_says_when_no_one_else_is_there(client_logged):
    UserFactory(username="cid", email="cid@cid.lt", journal=JournalFactory(title="C"))

    content = tab_fragment(client_logged, "/settings/users/")

    assert [
        (hooks_of(classes, "alert", "alert-warning"), text)
        for classes, text in NOTICE.findall(content)
    ] == [(("alert",), "Nėra papildomų vartotojų.")]


# (username, its cell's acts, email, the Admin cell's icon, its other attributes)
# of each row
USER_ROW = re.compile(
    rf"<tr>\s*<td>\s*<span {hook('lead-cell')}>\s*([^<]*?)\s*"
    r"(<button\b(?:(?!</td>)[\s\S])*)</td>\s*"
    r"<td[^>]*>([^<]*)</td>\s*"
    r'<td[^>]*>\s*(?:<i class="([^"]*)"([^>]*)></i>)?\s*</td>\s*</tr>'
)


def test_users_list_draws_a_row_per_other_user(main_user, client_logged):
    ana = UserFactory(
        username="ana", email="ana@ana.lt", is_superuser=True, journal=main_user.journal
    )
    ben = UserFactory(
        username="ben",
        email="ben@ben.lt",
        is_superuser=False,
        journal=main_user.journal,
    )
    UserFactory(username="cid", email="cid@cid.lt", journal=JournalFactory(title="C"))

    content = client_logged.get(reverse("users:tab_users")).content.decode()
    actual = [
        (
            name,
            ROW_ACT.findall(acts),
            email,
            [icon for icon in mark.split() if icon.startswith("bi-")],
            attrs.strip(),
        )
        for name, acts, email, mark, attrs in USER_ROW.findall(content)
    ]

    assert re.findall(r"<th\b[^>]*>([^<]*)</th>", content) == [
        "Vartotojas",
        "El. paštas",
        "Administratorius",
    ]
    assert sorted(actual) == [
        (
            "ana",
            [(delete_url(ana), "Trinti")],
            "ana@ana.lt",
            ["bi-check-circle"],
            'role="img" aria-label="Administratorius"',
        ),
        ("ben", [(delete_url(ben), "Trinti")], "ben@ben.lt", [], ""),
    ]


# a table's start tag, right inside the box it scrolls in on a phone
BOXED_TABLE = re.compile(
    rf"{element('div', 'table-responsive')}[^>]*>\s*(<table\b[^>]*>)"
)


def test_the_users_table_is_the_shared_one_with_no_pinned_header(
    main_user, client_logged
):
    UserFactory(username="ana", email="ana@ana.lt", journal=main_user.journal)
    shells = table_shells(*PAPER_TABLE_HOOKS)

    content = tab_fragment(client_logged, "/settings/users/")
    boxed = "".join(BOXED_TABLE.findall(content))

    assert shells(content) == shells(boxed) == [(("hover", "main", "striped"), "")]


def test_users_delete_load_form(main_user, client_logged):
    u1 = UserFactory(username="X", email="x@x.x", journal=main_user.journal)

    url = delete_url(u1)
    response = client_logged.get(url, {})
    actual = response.content.decode()

    assert response.status_code == 200
    form = r'<form\b(?=[^>]*\sid="delete-form")[^>]*\shx-post="([^"]*)"'
    assert re.findall(form, actual) == [url]
    assert "Ar tikrai norite ištrinti: <strong>X</strong>?" in actual
    title = rf"{element('h5', 'modal-title')}[^>]*>([^<]*)</h5>"
    assert re.findall(title, actual) == ["Trinti vartotoją"]


def test_users_delete(main_user, client_logged):
    u1 = UserFactory(username="X", email="x@x.x", journal=main_user.journal)
    kept = UserFactory(username="Y", email="y@x.x", journal=main_user.journal)

    response = client_logged.post(delete_url(u1), {})

    assert (
        set(User.objects.values_list("pk", flat=True)),
        json.loads(response.headers.get("HX-Trigger", "null")),
    ) == ({main_user.pk, kept.pk}, {"reload": {}})


def test_a_settings_form_posts_into_its_tab(main_user, client_logged):
    ExpenseTypeFactory(title="X", journal=main_user.journal)

    content = tab_fragment(client_logged, "/settings/journal/")
    forms = [
        dict(ATTRIBUTE.findall(attrs))
        for attrs in re.findall(r"<form\b([^>]*)>", content)
    ]

    assert [
        {name: form.get(name) for name in ("hx-post", "hx-target", "hx-sync")}
        for form in forms
    ] == [
        {
            "hx-post": "/settings/journal/",
            "hx-target": "#tab_content",
            "hx-sync": "#tab_content:drop",
        }
    ]
    assert CONTROL.findall(content) == [
        ("input", "hidden", "csrfmiddlewaretoken"),
        ("select", "", "lang"),
        ("input", "text", "title"),
        ("input", "checkbox", "choices"),
        ("input", "checkbox", "savings"),
        *[("input", "checkbox", "menu")] * 11,
    ]


def _parts(content):
    """(name, description) of each part, read by the ids its group points at."""
    texts = dict(
        re.findall(r'<(?:h2|p|div) id="([^"]*)"[^>]*>\s*([^<]+?)\s*<', content)
    )
    texts |= {
        id_: error
        for id_, error in re.findall(
            rf'<div id="([^"]*)"><div {hook("invalid-feedback")}>([^<]*)<', content
        )
    }
    return [
        (texts[name], [texts[id_] for id_ in described.split()])
        for name, described in re.findall(
            r'role="group" aria-labelledby="([^"]*)" aria-describedby="([^"]*)"',
            content,
        )
    ]


SITE_PART = ("Svetainė", ["Kalba ir pavadinimas visiems jos vartotojams."])
CUTS_NOTE = (
    "Pažymėkite, ko atsisakytumėte netekę pajamų. Pagal tai pradžios puslapio "
    "lentelė „Be pajamų“ skaičiuoja, kiek laiko užteks pinigų."
)
MENU_PART = (
    "Dažnai naudojami meniu skyriai",
    [
        "Pažymėti skyriai meniu stovi pirmi, telefone – grupėje „Dažnai“. Kiti – "
        "po jų, grupėje „Kartais“. Galioja tik jums."
    ],
)


def test_each_part_of_the_settings_is_named_and_described(client_logged):
    content = tab_fragment(client_logged, "/settings/journal/")

    assert _parts(content) == [
        SITE_PART,
        ("Nebūtinos išlaidos", [CUTS_NOTE]),
        MENU_PART,
    ]


NO_TYPES = "Išlaidų rūšių dar nėra."


@pytest.mark.parametrize(
    "journal, says_so, boxes",
    [
        pytest.param(
            lambda user: JournalFactory(title="C"), 1, ["savings"], id="no_types"
        ),
        pytest.param(lambda user: user.journal, 0, ["choices", "savings"], id="a_type"),
    ],
)
def test_the_settings_say_when_there_are_no_expense_types(
    main_user, client_logged, journal, says_so, boxes
):
    ExpenseTypeFactory(title="X", journal=journal(main_user))

    content = tab_fragment(client_logged, "/settings/journal/")
    checkboxes = [
        name for _, kind, name in CONTROL.findall(content) if kind == "checkbox"
    ]

    assert (content.count(NO_TYPES), checkboxes) == (says_so, boxes + ["menu"] * 11)


def test_the_old_unnecessary_tab_lands_on_the_settings_page(client_logged):
    response = client_logged.get("/settings/unnecessary/")

    assert (response.status_code, response["Location"]) == (302, "/settings/")


def test_a_save_to_the_old_unnecessary_tab_is_refused(main_user, client_logged):
    journal = main_user.journal
    journal.unnecessary_savings = False
    journal.unnecessary_expenses = "[]"
    journal.save()
    kind = ExpenseTypeFactory(title="X", journal=journal)

    response = client_logged.post(
        "/settings/unnecessary/", {"savings": True, "choices": [kind.pk]}
    )
    journal.refresh_from_db()

    assert (
        response.status_code,
        journal.unnecessary_savings,
        journal.unnecessary_expenses,
    ) == (405, False, "[]")


@pytest.fixture(name="kinds")
def fixture_kinds(main_user):
    """Two expense types of a journal whose settings differ from SAVED in each part."""
    journal = main_user.journal
    journal.title = "Mine"
    journal.lang = "lt"
    journal.unnecessary_savings = False
    journal.unnecessary_expenses = "[]"
    journal.save()
    main_user.username, main_user.menu_sometimes = "jonas", ["charts"]
    main_user.save()
    return [
        ExpenseTypeFactory(title="X", journal=journal),
        ExpenseTypeFactory(title="Y", journal=journal),
    ]


# what a save posts, a row's own refused value laid over it
SAVED = {
    "lang": "en",
    "title": "Theirs",
    "savings": True,
    "menu": ["books", "savings"],
}


def _short_title(kinds):
    return {"title": "xx", "choices": [kinds[0].pk]}


def _a_language_there_is_not(kinds):
    return {"lang": "x", "choices": [kinds[0].pk]}


def _another_journals_type(kinds):
    theirs = ExpenseTypeFactory(title="Z", journal=JournalFactory(title="C"))
    return {"choices": [kinds[0].pk, theirs.pk]}


def _a_key_that_is_no_number(kinds):
    return {"choices": [kinds[0].pk, "abc"]}


def _more_types_than_the_column_holds(kinds):
    more = [
        ExpenseTypeFactory(title=f"T{i}", journal=kinds[0].journal) for i in range(99)
    ]
    return {"choices": [kinds[0].pk, *(kind.pk for kind in more)]}


def _a_key_that_is_no_section(kinds):
    return {"choices": [kinds[0].pk], "menu": ["books", "settings"]}


# the key of each ticked section of the main menu
TICKED_SECTION = re.compile(
    r'<input type="checkbox" name="menu" value="(\w+)"[^>]*\schecked\b'
)
# the key of each ticked type
TICKED = re.compile(r'<input type="checkbox"[^>]*\svalue="(\d+)"[^>]*\schecked\b')
# the id of each element the browser is to focus
AUTOFOCUSED = re.compile(
    r'<(?:input|select|p)\b(?=[^>]*\sautofocus\b)[^>]*\sid="([^"]*)"'
)


@pytest.mark.parametrize(
    "posted, errors, focused",
    [
        pytest.param(
            _short_title,
            {"id_title_error": too_short(3, 2)},
            ["id_title"],
            id="short_title",
        ),
        pytest.param(
            _a_language_there_is_not,
            {"id_lang_error": not_a_choice("x")},
            ["id_lang"],
            id="no_such_language",
        ),
        pytest.param(
            _another_journals_type,
            {"id_choices_error": not_a_choice("{last}")},
            ["id_choices_0"],
            id="another_journals_type",
        ),
        pytest.param(
            _a_key_that_is_no_number,
            {"id_choices_error": "“abc” is not a valid value."},
            ["id_choices_0"],
            id="a_key_that_is_no_number",
        ),
        pytest.param(
            _more_types_than_the_column_holds,
            {"id_choices_error": "Pažymėta per daug išlaidų rūšių."},
            ["id_choices_0"],
            id="more_types_than_the_column_holds",
        ),
        pytest.param(
            _a_key_that_is_no_section,
            {"id_menu_error": not_a_choice("settings")},
            ["id_menu_0"],
            id="a_key_that_is_no_section",
        ),
        pytest.param(
            lambda kinds: {"title": "xx", "choices": [kinds[0].pk, "abc"]},
            {
                "id_title_error": too_short(3, 2),
                "id_choices_error": "“abc” is not a valid value.",
            },
            ["id_title"],
            id="two_parts",
        ),
    ],
)
def test_a_refused_save_draws_every_posted_part_back(
    client_logged, kinds, posted, errors, focused
):
    data = SAVED | posted(kinds)
    own = {kind.pk for kind in kinds[0].journal.expense_types.all()}

    content = client_logged.post(
        "/settings/journal/", data, headers={"HX-Request": "true"}
    ).content.decode()

    assert PAGE_TITLE.findall(content) == ["Nustatymai | Svetainės nustatymai"]
    drawn = re.findall(
        rf'<div id="(\w*)"><div {hook("invalid-feedback")}>([^<]*)</div>', content
    )
    last = data["choices"][-1]
    assert dict(drawn) == {id_: text.format(last=last) for id_, text in errors.items()}
    assert AUTOFOCUSED.findall(content) == focused
    picked = {value for value, selected, _ in OPTIONS.findall(content) if selected}
    assert picked == {"en", "lt"} & {data["lang"]}
    assert field_value(content, "title") == data["title"]
    assert {int(pk) for pk in TICKED.findall(content)} == own & set(data["choices"])
    assert re.search(r'<input[^>]*\sname="savings"[^>]*\schecked\b', content)
    sections = [key for key in data["menu"] if key != "settings"]
    assert TICKED_SECTION.findall(content) == sections


@pytest.mark.parametrize(
    "posted",
    [
        pytest.param(_short_title, id="short_title"),
        pytest.param(_a_language_there_is_not, id="no_such_language"),
        pytest.param(_another_journals_type, id="another_journals_type"),
        pytest.param(_a_key_that_is_no_number, id="a_key_that_is_no_number"),
        pytest.param(
            _more_types_than_the_column_holds, id="more_types_than_the_column_holds"
        ),
        pytest.param(_a_key_that_is_no_section, id="a_key_that_is_no_section"),
    ],
)
def test_one_refused_part_saves_nothing_in_the_others(
    client_logged, main_user, kinds, posted
):
    client_logged.post("/settings/journal/", SAVED | posted(kinds))
    journal = Journal.objects.get(pk=kinds[0].journal.pk)
    main_user.refresh_from_db()

    assert (
        journal.title,
        journal.lang,
        journal.unnecessary_savings,
        journal.unnecessary_expenses,
        main_user.menu_sometimes,
    ) == ("Mine", "lt", False, "[]", ["charts"])


def _titles_and_groups():
    """The journal's title, and each of its users' second group, by username."""
    return (
        Journal.objects.get(users__username="jonas").title,
        dict(User.objects.values_list("username", "menu_sometimes")),
    )


def test_a_save_keeps_the_journal_and_the_users_own_menu(
    client_logged, main_user, kinds
):
    UserFactory(
        username="ana",
        email="ana@ana.lt",
        journal=main_user.journal,
        menu_sometimes=["plans"],
    )
    often = ["incomes", "transactions", "drinks", "counts", "detailed", "savings"]

    client_logged.post("/settings/journal/", SAVED | {"menu": often})

    assert _titles_and_groups() == (
        "Theirs",
        {"jonas": ["expenses", "books", "debts", "plans", "charts"], "ana": ["plans"]},
    )


def test_a_failed_save_of_the_menu_leaves_the_journal_as_it_was(client_logged, kinds):
    def fail(**kwargs):
        raise RuntimeError("the user is not saved")

    pre_save.connect(fail, sender=User)
    try:
        with pytest.raises(RuntimeError, match="the user is not saved"):
            client_logged.post("/settings/journal/", SAVED)
    finally:
        pre_save.disconnect(fail, sender=User)

    assert _titles_and_groups() == ("Mine", {"jonas": ["charts"]})


@pytest.mark.parametrize(
    "chosen, ticked",
    [
        pytest.param(
            {},
            ["expenses", "incomes", "transactions", "drinks", "counts", "books"],
            id="never_chosen",
        ),
        pytest.param(
            {
                "menu_sometimes": [
                    "expenses",
                    "incomes",
                    "transactions",
                    "drinks",
                    "books",
                    "detailed",
                    "debts",
                    "plans",
                    "charts",
                ]
            },
            ["counts", "savings"],
            id="chosen",
        ),
    ],
)
def test_the_settings_open_with_the_users_sections_ticked(
    client_logged, main_user, chosen, ticked
):
    vars(main_user).update(chosen)
    main_user.save()

    content = tab_fragment(client_logged, "/settings/journal/")

    assert TICKED_SECTION.findall(content) == ticked


def test_a_parts_errors_are_in_its_groups_description(client_logged):
    response = client_logged.post(
        "/settings/journal/",
        {"lang": "x", "title": "xx", "choices": ["abc"], "menu": ["x"]},
    )

    name, note = SITE_PART
    menu_name, menu_note = MENU_PART
    assert _parts(response.content.decode()) == [
        (name, [*note, not_a_choice("x"), too_short(3, 2)]),
        ("Nebūtinos išlaidos", [CUTS_NOTE, "“abc” is not a valid value."]),
        (menu_name, [*menu_note, not_a_choice("x")]),
    ]


def test_a_tick_on_a_type_deleted_since_is_refused_with_no_types_left(client_logged):
    response = client_logged.post(
        "/settings/journal/", {"lang": "lt", "title": "Mine", "choices": ["909"]}
    )
    content = response.content.decode()

    assert (
        content.count(NO_TYPES),
        content.count(not_a_choice(909)),
        AUTOFOCUSED.findall(content),
    ) == (1, 1, ["settings-cuts-empty"])


@pytest.mark.parametrize(
    "data, saved, answer, seed_lang",
    [
        pytest.param(
            lambda types: {
                "lang": "lt",
                "title": "Theirs",
                "savings": True,
                "choices": [kind.pk for kind in types],
            },
            lambda types: ("Theirs", "lt", True, f"[{types[0].pk}, {types[1].pk}]"),
            lambda: (
                200,
                "",
                reverse("users:settings_index"),
                {settings.LANGUAGE_COOKIE_NAME: "lt"},
            ),
            "en",
            id="journal_lt",
        ),
        pytest.param(
            lambda types: {"lang": "en", "title": "Theirs"},
            lambda types: ("Theirs", "en", False, "[]"),
            lambda: (
                200,
                "",
                reverse("users:settings_index"),
                {settings.LANGUAGE_COOKIE_NAME: "en"},
            ),
            "lt",
            id="journal_en",
        ),
    ],
)
def test_a_settings_form_saves_the_journal(
    client_logged, main_user, data, saved, answer, seed_lang
):
    journal = main_user.journal
    journal.title = "Mine"
    journal.lang = seed_lang
    journal.unnecessary_savings = False
    journal.unnecessary_expenses = "[]"
    journal.save()
    types = [
        ExpenseTypeFactory(title="X", journal=journal),
        ExpenseTypeFactory(title="Y", journal=journal),
    ]

    # the mutation run counts a crash as survived: read a broken view as its status
    client_logged.raise_request_exception = False
    response = client_logged.post(reverse("users:tab_journal"), data(types))
    journal.refresh_from_db()

    assert (
        journal.title,
        journal.lang,
        journal.unnecessary_savings,
        journal.unnecessary_expenses,
    ) == saved(types)
    assert (
        response.status_code,
        response.get("Location", ""),
        response.get("HX-Redirect", ""),
        {name: cookie.value for name, cookie in response.cookies.items()},
    ) == answer()
