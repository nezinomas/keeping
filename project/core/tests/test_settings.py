import copy
import importlib
import logging
import logging.config
import os
import subprocess
import sys
import tomllib

import pytest
from django.conf import Settings, settings
from django.core import mail
from django.core.checks.security.base import check_csp_nonce_context_processor
from django.core.files.storage import FileSystemStorage, StorageHandler
from django.core.mail.backends import console, smtp
from django.http import HttpResponse
from django.middleware.security import SecurityMiddleware
from django.test import override_settings
from django.utils.log import configure_logging
from django_cotton.apps import wrap_loaders

from ...config.settings import base

BASE = "project.config.settings.base"
PRODUCTION = "project.config.settings.production"
DEVELOP = "project.config.settings.develop"
TESTING = "project.config.settings.testing"
EACH_RUN_MODULE = pytest.mark.parametrize(
    "module", [PRODUCTION, DEVELOP, TESTING], ids=["production", "develop", "testing"]
)
COTTON_LOADERS = [
    (
        "django.template.loaders.cached.Loader",
        [
            "django_cotton.cotton_loader.Loader",
            "django.template.loaders.filesystem.Loader",
            "django.template.loaders.app_directories.Loader",
        ],
    )
]


@pytest.fixture
def fresh_import(monkeypatch):
    """Import `module` anew; at the test's end, a module imported before is put back
    in `sys.modules` and as its package's attribute."""

    def _import(module):
        package, _, name = module.rpartition(".")
        monkeypatch.delitem(sys.modules, module, raising=False)
        monkeypatch.delattr(sys.modules[package], name, raising=False)
        return importlib.import_module(module)

    return _import


@pytest.fixture
def settings_of(fresh_import):
    """A module's settings as `django.conf.Settings` loads them, its defaults filled
    in."""

    def _settings(module):
        fresh_import(module)
        return Settings(module)

    return _settings


@pytest.fixture
def production(settings_of):
    return settings_of(PRODUCTION)


@EACH_RUN_MODULE
def test_importing_a_settings_module_leaves_base_alone(fresh_import, module):
    fresh_base = fresh_import(BASE)
    before = copy.deepcopy((fresh_base.TEMPLATES, fresh_base.INSTALLED_APPS))

    fresh_import(module)

    assert (fresh_base.TEMPLATES, fresh_base.INSTALLED_APPS) == before


@EACH_RUN_MODULE
def test_a_settings_modules_templates_run_the_loaders_it_spells(fresh_import, module):
    # cotton's ready() rewrote the running base's TEMPLATES: read a fresh base's
    fresh_import(BASE)
    templates = copy.deepcopy(fresh_import(module).TEMPLATES)
    spelled = copy.deepcopy(templates[0]["OPTIONS"]["loaders"])

    with override_settings(TEMPLATES=templates):
        wrap_loaders("django")  # django-cotton's ready(), at every start
        running = copy.deepcopy(settings.TEMPLATES[0]["OPTIONS"]["loaders"])

    assert (spelled, running) == (COTTON_LOADERS, COTTON_LOADERS)


@EACH_RUN_MODULE
def test_a_settings_module_keeps_uploads_on_disk(settings_of, module):
    uploads = StorageHandler(settings_of(module).STORAGES)["default"]

    assert type(uploads) is FileSystemStorage


def test_production_runs_with_debug_off(production):
    assert production.DEBUG is False


@EACH_RUN_MODULE
def test_a_settings_module_serves_the_hosts_the_conf_names(
    monkeypatch, fresh_import, settings_of, module
):
    load = tomllib.load

    def conf_naming_a_host(file):
        conf = load(file)
        conf["django"]["ALLOWED_HOSTS"] = ["keeping.example"]
        return conf

    monkeypatch.setattr(tomllib, "load", conf_naming_a_host)
    fresh_import(BASE)

    assert settings_of(module).ALLOWED_HOSTS == ["keeping.example"]


@pytest.mark.parametrize(
    "module, backend, options",
    [
        pytest.param(
            PRODUCTION,
            smtp.EmailBackend,
            {"host": "localhost"},
            id="production",
        ),
        pytest.param(
            DEVELOP,
            console.EmailBackend,
            {},
            id="develop",
        ),
    ],
)
def test_production_and_develop_mail_through_the_backend_and_options_they_spell(
    settings_of, module, backend, options
):
    with override_settings(MAILERS=settings_of(module).MAILERS):
        try:
            default = mail.mailers.default
        # so a mailer Django refuses fails the assert, its type shown
        except mail.InvalidMailer as refused:
            default = refused

    spelled = {name: value for name, value in vars(default).items() if name in options}
    assert (type(default), spelled) == (backend, options)


def test_production_hands_media_to_the_servers_internal_location(production):
    # the `location` keeping's nginx vhost serves the files from
    assert production.MEDIA_ACCEL_PREFIX == "/protected-media/"


def test_production_asks_browsers_for_https_a_year_subdomains_too_preloaded(
    production, rf
):
    hsts = {
        name: getattr(production, name)
        for name in (
            "SECURE_HSTS_SECONDS",
            "SECURE_HSTS_INCLUDE_SUBDOMAINS",
            "SECURE_HSTS_PRELOAD",
        )
    }

    with override_settings(**hsts):
        response = SecurityMiddleware(lambda request: HttpResponse())(
            rf.get("/", secure=True)
        )

    assert response.headers["Strict-Transport-Security"] == (
        "max-age=31536000; includeSubDomains; preload"
    )


def test_production_csp_nonce_reaches_the_templates(production):
    with override_settings(
        MIDDLEWARE=production.MIDDLEWARE,
        SECURE_CSP=production.SECURE_CSP,
        TEMPLATES=production.TEMPLATES,
    ):
        assert check_csp_nonce_context_processor(None) == []


def _handlers_reached(logger: logging.Logger) -> set[str]:
    names = set()
    while logger:
        names |= {handler.name for handler in logger.handlers if handler.name}
        if not logger.propagate:
            break
        logger = logger.parent
    return names


@pytest.fixture
def production_logging(production, tmp_path):
    config = copy.deepcopy(production.LOGGING)
    config["handlers"]["logfile"]["filename"] = str(tmp_path / "keeping.log")
    logging.config.dictConfig(config)
    yield
    for name in config["loggers"]:
        logger = logging.getLogger(name)
        for handler in logger.handlers:
            handler.close()
        logger.handlers = []
        logger.propagate = True
        logger.setLevel(logging.NOTSET)
    configure_logging(settings.LOGGING_CONFIG, settings.LOGGING)


@pytest.mark.parametrize("name", ["project.bookkeeping.views", "django.request"])
def test_production_logs_an_error_to_the_file_only(production_logging, name):
    logger = logging.getLogger(name)

    assert (_handlers_reached(logger), logger.getEffectiveLevel()) == (
        {"logfile"},
        logging.ERROR,
    )


# a module the repo's .conf does not name (it names develop), so a .conf left unpatched
# fails the conf rows; the server's is seen winning
CONF_MODULE = TESTING
SERVER_MODULE = DEVELOP
# each entry point runs in a process whose .conf names CONF_MODULE
CONF_NAMING_THE_MODULE = (
    "from project.core.tests.entry_point_conf import conf_names; "
    f"conf_names({CONF_MODULE!r}); "
)
WSGI_ARGS = [
    "-c",
    CONF_NAMING_THE_MODULE
    + "from django.conf import settings; from project.config import wsgi; "
    "print(type(wsgi.application).__name__, settings.SETTINGS_MODULE)",
]
MANAGE_ARGS = [
    "-c",
    CONF_NAMING_THE_MODULE
    + "import runpy, sys; sys.argv = ['manage.py', 'shell', '--no-imports', '-c', "
    "'from django.conf import settings; print(settings.SETTINGS_MODULE)']; "
    "runpy.run_path('manage.py', run_name='__main__')",
]
RUNSERVER_ARGS = [
    "manage.py",
    "shell",
    "--no-imports",
    "-c",
    "from django.core.management import get_commands; "
    "print(get_commands()['runserver'])",
]
ENV_WITHOUT_SETTINGS_MODULE = {
    k: v for k, v in os.environ.items() if k != "DJANGO_SETTINGS_MODULE"
}


ENTRY_POINT_RUNS = {
    "wsgi_conf": (WSGI_ARGS, ENV_WITHOUT_SETTINGS_MODULE),
    "wsgi_server": (
        WSGI_ARGS,
        {**ENV_WITHOUT_SETTINGS_MODULE, "DJANGO_SETTINGS_MODULE": SERVER_MODULE},
    ),
    "manage_conf": (MANAGE_ARGS, ENV_WITHOUT_SETTINGS_MODULE),
    "manage_server": (
        MANAGE_ARGS,
        {**ENV_WITHOUT_SETTINGS_MODULE, "DJANGO_SETTINGS_MODULE": SERVER_MODULE},
    ),
    "runserver": (
        RUNSERVER_ARGS,
        {**ENV_WITHOUT_SETTINGS_MODULE, "DJANGO_SETTINGS_MODULE": DEVELOP},
    ),
}


@pytest.fixture(name="entry_point_runs", scope="module")
def fixture_entry_point_runs():
    # the five interpreters start at once: each pays a Django start-up
    processes = {
        name: subprocess.Popen(
            [sys.executable, *args],
            cwd=base.PROJECT_ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for name, (args, env) in ENTRY_POINT_RUNS.items()
    }
    runs = {}
    try:
        for name, process in processes.items():
            stdout, stderr = process.communicate()
            runs[name] = (process.returncode, stderr, stdout.split())
    finally:
        # an interrupted read leaves no interpreter running
        for process in processes.values():
            if process.poll() is None:
                process.kill()
                process.wait()

    return runs


@pytest.mark.parametrize(
    "run, printed",
    [
        pytest.param("wsgi_conf", ["WSGIHandler", CONF_MODULE], id="wsgi_conf"),
        pytest.param("wsgi_server", ["WSGIHandler", SERVER_MODULE], id="wsgi_server"),
        pytest.param("manage_conf", [CONF_MODULE], id="manage_conf"),
        pytest.param("manage_server", [SERVER_MODULE], id="manage_server"),
    ],
)
def test_an_entry_point_runs_the_servers_settings_module_else_the_conf_files(
    entry_point_runs, run, printed
):
    assert entry_point_runs[run] == (0, "", printed)


def test_develop_runs_the_projects_runserver(entry_point_runs):
    assert entry_point_runs["runserver"] == (0, "", ["project.config"])
