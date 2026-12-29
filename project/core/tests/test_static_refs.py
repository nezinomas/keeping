import os
import re
from pathlib import Path

import pytest
from django.conf import Settings, settings
from django.contrib.staticfiles import finders
from django.templatetags.static import static

STATIC = re.compile(r"""\{%\s*static\s+['"]([^'"]+)['"]""")
CSS_URL = re.compile(r"""url\(["']?/static/([^"')?#]+)""")


def test_every_static_file_a_template_names_exists():
    root = Path(settings.SITE_ROOT)
    missing = [
        f"{template.relative_to(root).as_posix()}: {name}"
        for template in root.glob("**/templates/**/*.html")
        for name in STATIC.findall(template.read_text(encoding="utf-8"))
        if not finders.find(name)
    ]

    assert missing == []


def test_every_static_file_the_bundle_draws_exists():
    bundle = Path(settings.SITE_ROOT) / "static/css/main.min.css"
    names = CSS_URL.findall(bundle.read_text(encoding="utf-8"))
    missing = [name for name in names if not finders.find(name)]

    assert ("images/404.jpg" in names, missing) == (True, [])


@pytest.fixture
def develop_static(settings, tmp_path):
    """A folder of static files, served by the storage the develop settings name."""
    settings.STATICFILES_DIRS = [tmp_path]
    settings.STORAGES = Settings("project.config.settings.develop").STORAGES
    return tmp_path


def test_a_changed_static_file_gets_a_new_address_in_develop(develop_static):
    script = develop_static / "picker.js"
    script.write_text("old()")
    os.utime(script, ns=(0, 10**8))
    old = static("picker.js")
    unchanged = static("picker.js")
    # saved again within the same second
    os.utime(script, ns=(0, 2 * 10**8))

    new = static("picker.js")

    assert [url.partition("?")[0] for url in (old, new)] == ["/static/picker.js"] * 2
    assert (unchanged == old, new == old) == (True, False)


@pytest.mark.parametrize("name", ["", "absent.js"])
def test_a_name_that_is_no_file_keeps_its_plain_address_in_develop(
    develop_static, name
):
    assert static(name) == f"/static/{name}"
