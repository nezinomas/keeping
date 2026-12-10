import json
import logging
import re
from datetime import date

import pytest
import time_machine
from django.db import DatabaseError
from django.test import Client
from django.urls import reverse

from ....accounts.tests.factories import AccountBalance, AccountFactory
from ....core.tests.utils import setup_view, tab_fragment
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory
from ....journals.tests.factories import JournalFactory
from ....pensions.tests.factories import (
    PensionBalance,
    PensionFactory,
    PensionTypeFactory,
)
from ....savings.tests.factories import (
    SavingBalance,
    SavingFactory,
    SavingTypeFactory,
)
from ....users.tests.factories import UserFactory
from ... import balance_sources, views
from ..helper import FAILED_REFRESH, check_line_swaps, check_lines

pytestmark = pytest.mark.django_db


BALANCES = (AccountBalance, SavingBalance, PensionBalance)
URL = reverse("bookkeeping:regenerate_balances")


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


def test_a_refresh_whose_pensions_sync_fails_changes_no_balance(client_logged, mocker):
    before = _stale_balances()
    mocker.patch.object(balance_sources, "sync_pensions", side_effect=DatabaseError)
    client_logged.raise_request_exception = False

    client_logged.post(URL, {"tab": "accounts"})

    assert _balance_rows() == before


# a database failure answers the Tab's Check line in its failed state, its button kept
@pytest.mark.parametrize(
    "tab, button_id, line_id",
    [
        ("accounts", "refresh-accounts", "check-line-accounts"),
        ("savings", "refresh-savings", "check-line-savings"),
    ],
)
def test_a_refresh_failing_in_the_database_answers_its_tab_s_failed_check_line(
    client_logged, mocker, logs, tab, button_id, line_id
):
    mocker.patch.object(balance_sources, "sync_pensions", side_effect=DatabaseError)

    response = client_logged.post(URL, {"tab": tab})
    content = response.content.decode()

    assert (
        response.status_code,
        response.headers.get("HX-Trigger"),
        [line[:4] for line in check_lines(content)],
        check_line_swaps(content),
        [
            (record.name, record.getMessage(), bool(record.exc_info))
            for record in logs.records
        ],
    ) == (
        200,
        None,
        [(("check-line--quiet",), FAILED_REFRESH, button_id, URL)],
        [(line_id, f"#{line_id}", "outerHTML", "#indicator")],
        [("project.bookkeeping.views", "Balances could not be recalculated", True)],
    )


# any other failure is a bug: it is not caught
def test_a_refresh_failing_on_a_bug_answers_500(client_logged, mocker):
    mocker.patch.object(balance_sources, "sync_pensions", side_effect=ValueError)
    client_logged.raise_request_exception = False

    response = client_logged.post(URL, {"tab": "accounts"})

    assert response.status_code == 500


@pytest.mark.parametrize(
    "data", [pytest.param({}, id="none"), pytest.param({"tab": "overview"}, id="other")]
)
def test_a_refresh_naming_no_balance_tab_is_refused_and_syncs_nothing(
    client_logged, data
):
    before = _stale_balances()

    response = client_logged.post(URL, data)

    assert (response.status_code, _balance_rows()) == (400, before)


def test_a_get_is_refused_and_syncs_nothing(client_logged):
    IncomeFactory()
    SavingFactory()
    PensionFactory()
    for balance in BALANCES:
        balance.objects.all().delete()

    response = client_logged.get(reverse("bookkeeping:regenerate_balances"))

    assert [response.status_code, *(b.objects.count() for b in BALANCES)] == [
        405,
        0,
        0,
        0,
    ]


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
    url = reverse("bookkeeping:regenerate_balances")

    statuses = [
        ("no token", client.post(url).status_code),
        *(
            (
                tab,
                client.post(
                    url, {"tab": tab}, headers={"X-CSRFToken": token}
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


def test_an_anonymous_post_lands_on_the_login(client):
    url = reverse("bookkeeping:regenerate_balances")

    response = client.post(url)

    assert response.url == f"{reverse('users:login')}?next={url}"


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

    client_logged.post(URL, {"tab": "accounts"})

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


# the syncs run once each, then the Tab reloads
@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            lambda stubs, response: [stub.call_count for stub in stubs],
            [1, 1, 1],
            id="syncs",
        ),
        pytest.param(
            lambda stubs, response: json.loads(response.headers["HX-Trigger"]),
            {"reload": {}},
            id="reloads",
        ),
    ],
)
def test_a_refresh_syncs_every_balance_once_then_reloads_the_tab(
    mocker, rf, read, expected
):
    request = rf.post("/fake/", {"tab": "accounts"})
    request.user = UserFactory.build()
    request.user.journal = JournalFactory.build()
    stubs = [
        mocker.patch.object(balance_sources, "sync_accounts"),
        mocker.patch.object(balance_sources, "sync_savings"),
        mocker.patch.object(balance_sources, "sync_pensions"),
    ]

    response = setup_view(views.RegenerateBalances(), request).post(request)

    assert read(stubs, response) == expected
