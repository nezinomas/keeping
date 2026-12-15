import copy
import importlib
import logging
import logging.config
import subprocess
import sys

import pytest
from django.conf import settings
from django.core.checks.security.base import check_csp_nonce_context_processor
from django.template.utils import EngineHandler
from django.test import override_settings
from django.utils.log import configure_logging

from ...config.settings import base

BASE = "project.config.settings.base"
PRODUCTION = "project.config.settings.production"
DEVELOP = "project.config.settings.develop"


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


@pytest.mark.parametrize("module", [PRODUCTION, DEVELOP], ids=["production", "develop"])
def test_importing_a_settings_module_leaves_base_alone(fresh_import, module):
    fresh_base = fresh_import(BASE)
    before = copy.deepcopy((fresh_base.TEMPLATES, fresh_base.INSTALLED_APPS))

    fresh_import(module)

    assert (fresh_base.TEMPLATES, fresh_base.INSTALLED_APPS) == before


def test_production_templates_cache_the_loaders(import_production):
    expected = copy.deepcopy(base.TEMPLATES)
    expected[0]["OPTIONS"]["loaders"] = [
        (
            "django.template.loaders.cached.Loader",
            [
                "django.template.loaders.filesystem.Loader",
                "django.template.loaders.app_directories.Loader",
            ],
        ),
    ]

    assert import_production().TEMPLATES == expected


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


def test_wsgi_builds_the_application_from_the_conf_file():
    run = subprocess.run(
        [
            sys.executable,
            "-c",
            "from django.conf import settings; from project.config import wsgi; "
            "print(type(wsgi.application).__name__, settings.SETTINGS_MODULE)",
        ],
        cwd=base.PROJECT_ROOT,
        capture_output=True,
        text=True,
    )

    assert (run.returncode, run.stderr, run.stdout.split()) == (
        0,
        "",
        ["WSGIHandler", base.ENV["DJANGO_SETTINGS_MODULE"]],
    )
