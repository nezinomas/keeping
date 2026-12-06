from datetime import UTC, date, datetime

import pytest
from django.core.management import call_command
from django.core.management.commands.runserver import Command as Runserver


def serve(**options):
    return {
        "today": date.today(),
        "clock": datetime.now(UTC),
        "addrport": options["addrport"],
        "use_reloader": options["use_reloader"],
    }


@pytest.fixture
def served(mocker):
    servers = []
    mocker.patch.object(
        Runserver, "handle", side_effect=lambda *a, **kw: servers.append(serve(**kw))
    )
    return servers


def run(args):
    try:
        call_command("runserver_with_date", *args)
    except Exception as e:
        return f"{type(e).__name__}: {e}"
    return ""


@pytest.mark.parametrize(
    "args, error, servers",
    [
        pytest.param(
            ["--date", "2026-03-15"],
            "",
            [
                {
                    "today": date(2026, 3, 15),
                    "clock": datetime(2026, 3, 15, tzinfo=UTC),
                    "addrport": "127.0.0.1:8000",
                    "use_reloader": True,
                }
            ],
            id="served",
        ),
        pytest.param(
            ["--date", "2025-12-15", "--port", "8125"],
            "",
            [
                {
                    "today": date(2025, 12, 15),
                    "clock": datetime(2025, 12, 15, tzinfo=UTC),
                    "addrport": "127.0.0.1:8125",
                    "use_reloader": True,
                }
            ],
            id="port",
        ),
        pytest.param(
            ["--date", "2025-12-15", "--noreload"],
            "",
            [
                {
                    "today": date(2025, 12, 15),
                    "clock": datetime(2025, 12, 15, tzinfo=UTC),
                    "addrport": "127.0.0.1:8000",
                    "use_reloader": False,
                }
            ],
            id="noreload",
        ),
        pytest.param(
            [],
            "CommandError: Error: the following arguments are required: --date",
            [],
            id="no-date",
        ),
        pytest.param(
            ["--date", "15.03.2026"],
            "CommandError: Invalid date format. Use YYYY-MM-DD.",
            [],
            id="malformed",
        ),
    ],
)
def test_runserver_with_date(args, error, servers, served):
    assert (run(args), served) == (error, servers)
