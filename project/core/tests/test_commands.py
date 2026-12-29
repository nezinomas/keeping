import gc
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
    """What the dev server's handler answers: its status, `Cache-Control` and body."""
    # the tests run with DEBUG off, where only --insecure serves static files
    handler = DevRunserver().get_handler(insecure_serving=True, **options)
    started = []
    answer = handler(request.environ, lambda *line: started.append(line))
    body = b"".join(answer)
    answer.close()
    [(status, headers)] = started
    return status, dict(headers).get("Cache-Control"), body


@pytest.mark.django_db
@pytest.mark.parametrize(
    "asked, answer",
    [
        pytest.param({}, ("200 OK", "no-cache", b"draw()"), id="first"),
        pytest.param(
            {"If-Modified-Since": "Sun, 15 Mar 2026 12:00:00 GMT"},
            ("304 Not Modified", "no-cache", b""),
            id="unchanged",
        ),
        # Wed sorts after the file's Sun: dates compared as text would answer 304
        pytest.param(
            {"If-Modified-Since": "Wed, 11 Mar 2026 12:00:00 GMT"},
            ("200 OK", "no-cache", b"draw()"),
            id="edited_since",
        ),
        pytest.param(
            {"If-Modified-Since": "Mon, 16 Mar 2026 12:00:00 GMT"},
            ("200 OK", "no-cache", b"draw()"),
            id="an_older_file_put_back",
        ),
    ],
)
def test_the_dev_server_has_a_browser_ask_for_each_static_file(
    rf, script, asked, answer
):
    assert ask(rf.get(script, headers=asked), use_static_handler=True) == answer


@pytest.mark.django_db
def test_the_dev_server_closes_an_unchanged_file_it_does_not_send(rf, script, recwarn):
    held = {"If-Modified-Since": "Sun, 15 Mar 2026 12:00:00 GMT"}

    ask(rf.get(script, headers=held), use_static_handler=True)

    # Python warns of a file dropped while open, once it collects the answer
    gc.collect()
    left_open = [str(w.message) for w in recwarn if "picker.js" in str(w.message)]
    assert left_open == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path, static, answer",
    [
        pytest.param("/", True, ("302 Found", "private"), id="login_redirect"),
        pytest.param(
            "/static/picker.js", False, ("404 Not Found", "private"), id="nostatic"
        ),
    ],
)
@pytest.mark.usefixtures("script")
def test_the_dev_server_hands_a_request_to_the_app(rf, path, static, answer):
    assert ask(rf.get(path), use_static_handler=static)[:2] == answer
