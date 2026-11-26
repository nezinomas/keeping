import re
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders

STATIC = re.compile(r"""\{%\s*static\s+['"]([^'"]+)['"]""")


def test_every_static_file_a_template_names_exists():
    root = Path(settings.SITE_ROOT)
    missing = [
        f"{template.relative_to(root).as_posix()}: {name}"
        for template in root.glob("**/templates/**/*.html")
        for name in STATIC.findall(template.read_text(encoding="utf-8"))
        if not finders.find(name)
    ]

    assert missing == []
