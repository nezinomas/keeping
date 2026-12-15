import copy
import importlib
import logging
import logging.config
import os
import subprocess
import sys

import pytest
from django.conf import settings
from django.core.checks.security.base import check_csp_nonce_context_processor
from django.template.utils import EngineHandler
from django.test import override_settings
from django.utils.log import configure_logging
from django_cotton.apps import wrap_loaders

from ...config.settings import base

BASE = "project.config.settings.base"
PRODUCTION = "project.config.settings.production"
DEVELOP = "project.config.settings.develop"
TESTING = "project.config.settings.testing"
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
def import_production(fresh_import):
    return lambda: fresh_import(PRODUCTION)


@pytest.mark.parametrize(
    "module", [PRODUCTION, DEVELOP, TESTING], ids=["production", "develop", "testing"]
)
def test_importing_a_settings_module_leaves_base_alone(fresh_import, module):
    fresh_base = fresh_import(BASE)
    before = copy.deepcopy((fresh_base.TEMPLATES, fresh_base.INSTALLED_APPS))

    fresh_import(module)

    assert (fresh_base.TEMPLATES, fresh_base.INSTALLED_APPS) == before


@pytest.mark.parametrize(
    "module", [PRODUCTION, DEVELOP, TESTING], ids=["production", "develop", "testing"]
)
def test_a_settings_modules_templates_run_the_loaders_it_spells(fresh_import, module):
    # cotton's ready() rewrote the running base's TEMPLATES: read a fresh base's
    fresh_import(BASE)
    templates = copy.deepcopy(fresh_import(module).TEMPLATES)
    spelled = copy.deepcopy(templates[0]["OPTIONS"]["loaders"])

    with override_settings(TEMPLATES=templates):
        wrap_loaders("django")  # django-cotton's ready(), at every start
        running = copy.deepcopy(settings.TEMPLATES[0]["OPTIONS"]["loaders"])

    assert (spelled, running) == (COTTON_LOADERS, COTTON_LOADERS)


def test_production_runs_with_debug_off(import_production):
    assert import_production().DEBUG is False


def test_production_templates_build_an_engine_that_caches(import_production):
    engine = EngineHandler(import_production().TEMPLATES)["django"]

    first, again = (engine.get_template("empty.html").template for _ in range(2))

    assert first is again


def test_production_csp_nonce_reaches_the_templates(import_production):
    production = import_production()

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
def production_logging(import_production, tmp_path):
    config = copy.deepcopy(import_production().LOGGING)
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


def test_production_logs_an_apps_error_to_the_file_only(production_logging):
    logger = logging.getLogger("project.bookkeeping.views")

    assert (_handlers_reached(logger), logger.getEffectiveLevel()) == (
        {"logfile"},
        logging.ERROR,
    )


WSGI_ARGS = [
    "-c",
    "from django.conf import settings; from project.config import wsgi; "
    "print(type(wsgi.application).__name__, settings.SETTINGS_MODULE)",
]
MANAGE_ARGS = [
    "manage.py",
    "shell",
    "--no-imports",
    "-c",
    "from django.conf import settings; print(settings.SETTINGS_MODULE)",
]
ENV_WITHOUT_SETTINGS_MODULE = {
    k: v for k, v in os.environ.items() if k != "DJANGO_SETTINGS_MODULE"
}
CONF_MODULE = base.ENV["DJANGO_SETTINGS_MODULE"]
# a module .conf does not name, so the server's is seen winning
SERVER_MODULE = DEVELOP if CONF_MODULE == TESTING else TESTING


@pytest.mark.parametrize(
    "args, env, printed",
    [
        pytest.param(
            WSGI_ARGS,
            ENV_WITHOUT_SETTINGS_MODULE,
            ["WSGIHandler", CONF_MODULE],
            id="wsgi_conf",
        ),
        pytest.param(
            WSGI_ARGS,
            {**ENV_WITHOUT_SETTINGS_MODULE, "DJANGO_SETTINGS_MODULE": SERVER_MODULE},
            ["WSGIHandler", SERVER_MODULE],
            id="wsgi_server",
        ),
        pytest.param(
            MANAGE_ARGS, ENV_WITHOUT_SETTINGS_MODULE, [CONF_MODULE], id="manage_conf"
        ),
        pytest.param(
            MANAGE_ARGS,
            {**ENV_WITHOUT_SETTINGS_MODULE, "DJANGO_SETTINGS_MODULE": SERVER_MODULE},
            [SERVER_MODULE],
            id="manage_server",
        ),
    ],
)
def test_an_entry_point_runs_the_servers_settings_module_else_the_conf_files(
    args, env, printed
):
    run = subprocess.run(
        [sys.executable, *args],
        cwd=base.PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )

    assert (run.returncode, run.stderr, run.stdout.split()) == (0, "", printed)
