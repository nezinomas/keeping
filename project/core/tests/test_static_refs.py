import re
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders

STATIC = re.compile(r"""\{%\s*static\s+['"]([^'"]+)['"]""")


def test_every_static_file_a_template_names_exists():
    # a commit deleted chart_month_targets.js while month.html still loaded it, and
    # every unit test passed (bookkeeping-month-paper-skin 10's audit)
    templates = Path(settings.SITE_ROOT).glob("**/templates/**/*.html")
    missing = [
        f"{template.name}: {name}"
        for template in templates
        for name in STATIC.findall(template.read_text(encoding="utf-8"))
        if not finders.find(name)
    ]

    assert missing == []
