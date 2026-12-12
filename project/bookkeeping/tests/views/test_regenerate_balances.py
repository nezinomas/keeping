import json
import logging
import re
from collections import namedtuple
from datetime import date

import pytest
import time_machine
from django.db import DatabaseError
from django.test import Client
from django.urls import reverse

from ....accounts.models import AccountBalance
from ....accounts.tests.factories import AccountFactory
from ....core.tests.utils import setup_view, tab_fragment, with_session
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory
from ....journals.tests.factories import JournalFactory
from ....pensions.models import PensionBalance
from ....pensions.tests.factories import PensionFactory, PensionTypeFactory
from ....savings.models import SavingBalance
from ....savings.tests.factories import SavingFactory, SavingTypeFactory
from ....users.tests.factories import UserFactory
from ... import balance_sources, views
from ..helper import (
    FAILED_REFRESH,
    QUIET,
    REFRESH_URL,
    check_line_swaps,
    check_lines,
)

pytestmark = pytest.mark.django_db


BALANCES = (AccountBalance, SavingBalance, PensionBalance)


def _stale_balances():
    """Balance rows built from records, then each record's price changed by an
    `update()`, which sends no signal, so a refresh would rewrite every kind."""
    for record in (
        IncomeFactory(price=100),
        SavingFactory(price=10),
        PensionFactory(price=10),
    ):
        type(record).objects.filter(pk=record.pk).update(price=record.price + 5)
    return _balance_rows()


@pytest.fixture
def logs(caplog, mocker):
    """`caplog` on the view's logger alone, the testing settings' `logging.disable`
    lifted; kept off the root, whose live log would print each record."""
    mocker.patch.object(views.logger, "propagate", False)
    views.logger.addHandler(caplog.handler)
    disabled = logging.root.manager.disable
    logging.disable(logging.NOTSET)
    yield caplog
    logging.disable(disabled)
    views.logger.removeHandler(caplog.handler)


def _balance_rows():
    return [list(balance.objects.order_by("pk").values()) for balance in BALANCES]


def _fail_pensions(mocker, error):
    mocker.patch.object(balance_sources, "sync_pensions", side_effect=error)


# what a refresh left: its answer, its logs, the balance rows before it
_Refresh = namedtuple("_Refresh", "response logs before")


def _failed_answer(refresh):
    """The failed answer: its status, trigger, Check line and swap."""
    content = refresh.response.content.decode()
    return (
        refresh.response.status_code,
        refresh.response.headers.get("HX-Trigger"),
        [line[:4] for line in check_lines(content)],
        check_line_swaps(content),
    )


def _failed_line(button_id, line_id):
    """The failed answer `_failed_answer` reads: no reload, the Check line in its
    failed state with its button kept, swapped whole."""
    return (
        200,
        None,
        [(QUIET, FAILED_REFRESH, button_id, REFRESH_URL)],
        [(line_id, f"#{line_id}", "outerHTML", "#indicator")],
    )


def _logged(refresh):
    return [
        (record.name, record.getMessage(), bool(record.exc_info))
        for record in refresh.logs.records
    ]


def _balance_changes(refresh):
    """Per balance kind, the rows the refresh added, then the rows it removed."""
    return [
        ([row for row in now if row not in was], [row for row in was if row not in now])
        for now, was in zip(_balance_rows(), refresh.before)
    ]


def _status(refresh):
    return refresh.response.status_code


NO_BALANCE_CHANGE = [([], [])] * 3
LOGGED_FAILURE = [
    ("project.bookkeeping.views", "Balances could not be recalculated", True)
]


@pytest.mark.parametrize(
    "tab, read, expected",
    [
        pytest.param(
            "accounts",
            _failed_answer,
            _failed_line("refresh-accounts", "check-line-accounts"),
            id="answers_accounts_failed_line",
        ),
        pytest.param(
            "savings",
            _failed_answer,
            _failed_line("refresh-savings", "check-line-savings"),
            id="answers_savings_failed_line",
        ),
        pytest.param(
            "accounts", _logged, LOGGED_FAILURE, id="logs_the_accounts_failure"
        ),
        pytest.param("savings", _logged, LOGGED_FAILURE, id="logs_the_savings_failure"),
        pytest.param(
            "accounts", _balance_changes, NO_BALANCE_CHANGE, id="changes_no_balance"
        ),
    ],
)
def test_what_a_refresh_failing_in_the_database_leaves(
    client_logged, mocker, logs, tab, read, expected
):
    before = _stale_balances()
    _fail_pensions(mocker, DatabaseError)

    response = client_logged.post(REFRESH_URL, {"tab": tab})

    assert read(_Refresh(response, logs, before)) == expected


@pytest.mark.parametrize(
    "arrange, read, expected",
    [
        pytest.param(
            lambda mocker: None,
            lambda response, flags: json.loads(response.headers["HX-Trigger"]),
            {"reload": {}},
            id="reloads",
        ),
        pytest.param(
            lambda mocker: None,
            lambda response, flags: flags,
            {views.REFRESHED: True},
            id="flags",
        ),
        pytest.param(
            lambda mocker: _fail_pensions(mocker, DatabaseError),
            lambda response, flags: flags,
            {},
            id="fails-unflagged",
        ),
    ],
)
def test_a_refresh_answers_a_reload_and_flags_the_session_only_once_committed(
    client_logged, mocker, arrange, read, expected
):
    arrange(mocker)
    before = set(client_logged.session.keys())

    response = client_logged.post(REFRESH_URL, {"tab": "accounts"})

    session = client_logged.session
    flags = {key: session[key] for key in session.keys() - before}
    assert read(response, flags) == expected


# any other failure is a bug: it is not caught
def test_a_refresh_failing_on_a_bug_answers_500(client_logged, mocker):
    _fail_pensions(mocker, ValueError)
    client_logged.raise_request_exception = False

    response = client_logged.post(REFRESH_URL, {"tab": "accounts"})

    assert response.status_code == 500


REFUSED = {
    "none": lambda client: client.post(REFRESH_URL, {}),
    "other": lambda client: client.post(REFRESH_URL, {"tab": "overview"}),
    "get": lambda client: client.get(REFRESH_URL),
}


@pytest.mark.parametrize(
    "refused, read, expected",
    [
        pytest.param("none", _status, 400, id="none-status"),
        pytest.param("other", _status, 400, id="other-status"),
        pytest.param("get", _status, 405, id="get-status"),
        pytest.param("none", _balance_changes, NO_BALANCE_CHANGE, id="none-syncs"),
        pytest.param("other", _balance_changes, NO_BALANCE_CHANGE, id="other-syncs"),
        pytest.param("get", _balance_changes, NO_BALANCE_CHANGE, id="get-syncs"),
    ],
)
def test_a_refresh_naming_no_balance_tab_or_sent_by_get_is_refused(
    client_logged, logs, refused, read, expected
):
    before = _stale_balances()

    response = REFUSED[refused](client_logged)

    assert read(_Refresh(response, logs, before)) == expected


def test_a_post_passes_csrf_only_with_each_buttons_token(main_user):
    IncomeFactory()
    SavingFactory()
    PensionFactory()
    client = Client(enforce_csrf_checks=True)
    client.force_login(main_user)
    content = "".join(
        tab_fragment(client, reverse(url_name))
        for url_name in ("bookkeeping:tab_overview", "bookkeeping:tab_funds")
    )
    tokens = re.findall(
        r'<button\b[^>]*\bid="refresh-\w+"[^>]*\bhx-vals=\'\{"tab":"(\w+)"\}\'[^>]*'
        r'\bhx-headers=\'\{"X-CSRFToken":"([^"]+)"\}\'',
        content,
    )
    statuses = [
        ("no token", client.post(REFRESH_URL).status_code),
        *(
            (
                tab,
                client.post(
                    REFRESH_URL, {"tab": tab}, headers={"X-CSRFToken": token}
                ).status_code,
            )
            for tab, token in tokens
        ),
    ]

    assert statuses == [
        ("no token", 403),
        ("accounts", 204),
        ("savings", 204),
    ]


# every year from the journal's first record to the next is rebuilt, each kind's rows
@time_machine.travel("1999-01-01")
def test_a_refresh_rebuilds_every_year_s_balance_rows(client_logged, main_user):
    cash = AccountFactory(title="Cash")
    for year in (1998, 1999):
        IncomeFactory(account=cash, date=date(year, 1, 1), price=1000)
        ExpenseFactory(account=cash, date=date(year, 1, 1), price=100)
    SavingFactory(
        account=cash,
        saving_type=SavingTypeFactory(title="Fund"),
        date=date(1999, 1, 1),
        price=150,
    )
    PensionFactory(
        pension_type=PensionTypeFactory(title="Pension"),
        date=date(1999, 1, 1),
        price=100,
    )
    for balance in BALANCES:
        balance.objects.all().delete()
    main_user.journal.first_record = date(1998, 1, 1)
    main_user.journal.save()

    client_logged.post(REFRESH_URL, {"tab": "accounts"})

    assert (
        _rows(AccountBalance, "account", "balance"),
        _rows(SavingBalance, "saving_type", "incomes"),
        _rows(PensionBalance, "pension_type", "incomes"),
    ) == (
        [("Cash", 1998, 900), ("Cash", 1999, 1650), ("Cash", 2000, 1650)],
        [("Fund", 1999, 150), ("Fund", 2000, 150)],
        [("Pension", 1999, 100), ("Pension", 2000, 100)],
    )


def _rows(balance, owner, figure):
    return list(
        balance.objects.order_by(f"{owner}__title", "year").values_list(
            f"{owner}__title", "year", figure
        )
    )


def test_a_refresh_syncs_every_balance_once(mocker, rf):
    request = with_session(rf.post("/fake/", {"tab": "accounts"}))
    request.user = UserFactory.build()
    request.user.journal = JournalFactory.build()
    stubs = [
        mocker.patch.object(balance_sources, "sync_accounts"),
        mocker.patch.object(balance_sources, "sync_savings"),
        mocker.patch.object(balance_sources, "sync_pensions"),
    ]

    setup_view(views.RegenerateBalances(), request).post(request)

    assert [stub.call_count for stub in stubs] == [1, 1, 1]
