import os
from datetime import UTC, date, datetime

import pytest
from django.core.management import call_command
from django.core.management.commands.runserver import Command as Runserver

from ...config.management.commands.runserver import Command as DevRunserver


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


@pytest.fixture
def script(settings, tmp_path):
    settings.STATICFILES_DIRS = [tmp_path]
    picker = tmp_path / "picker.js"
    picker.write_text("draw()")
    saved = datetime(2026, 3, 15, 12, tzinfo=UTC).timestamp()
    os.utime(picker, (saved, saved))
    return "/static/picker.js"


def ask(request, **options):
    """What the dev server's handler answers: its status and `Cache-Control`."""
    # the tests run with DEBUG off, where only --insecure serves static files
    handler = DevRunserver().get_handler(insecure_serving=True, **options)
    started = []
    handler(request.environ, lambda *answer: started.append(answer)).close()
    [(status, headers)] = started
    return status, dict(headers).get("Cache-Control")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "asked, static, answer",
    [
        pytest.param({}, True, ("200 OK", "no-cache"), id="first"),
        pytest.param(
            {"If-Modified-Since": "Sun, 15 Mar 2026 12:00:00 GMT"},
            True,
            ("304 Not Modified", "no-cache"),
            id="unchanged",
        ),
        pytest.param(
            {"If-Modified-Since": "Mon, 16 Mar 2026 12:00:00 GMT"},
            True,
            ("200 OK", "no-cache"),
            id="an_older_file_put_back",
        ),
        # the app answers, which knows no such page
        pytest.param({}, False, ("404 Not Found", "private"), id="nostatic"),
    ],
)
def test_the_dev_server_has_a_browser_ask_for_each_static_file(
    rf, script, asked, static, answer
):
    assert ask(rf.get(script, headers=asked), use_static_handler=static) == answer


@pytest.mark.django_db
def test_the_dev_server_hands_a_page_to_the_app(rf):
    # the login redirect
    assert ask(rf.get("/"), use_static_handler=True) == ("302 Found", "private")
