import re
from pathlib import Path
from types import SimpleNamespace

import debug_toolbar
import pytest
from django.conf import settings
from django.template import Context, Engine


def toolbar_html(nonce="abc"):
    """The toolbar's page part, no panel in it; the test settings lack its app."""
    engine = Engine(
        dirs=[
            settings.SITE_ROOT / "templates",
            Path(debug_toolbar.__file__).parent / "templates",
        ],
        libraries={
            "i18n": "django.templatetags.i18n",
            "static": "django.templatetags.static",
        },
    )
    toolbar = SimpleNamespace(csp_nonce=nonce, should_render_panels=True, config={})
    context = Context({"toolbar": toolbar, "use_shadow_dom": True})
    return engine.get_template("debug_toolbar/base.html").render(context)


@pytest.mark.parametrize(
    ("nonce", "tag"),
    [("abc", '<style nonce="abc">'), ("", "<style>")],
)
def test_the_toolbar_is_out_of_sight_before_its_stylesheet(nonce, tag):
    head = toolbar_html(nonce).partition("debug_toolbar/css/toolbar.css")[0]
    style = head.partition(tag)[2].partition("</style>")[0]

    actual = re.findall(r"(\S.*?) \{ (.*?) \}", style)

    assert actual == [
        (".djdt-hidden", "display: none;"),
        ("#djDebugToolbar, #djDebugToolbarHandle", "position: fixed; right: 100%;"),
    ]


def test_the_toolbar_keeps_its_own_styles_and_script():
    actual = re.findall(r"debug_toolbar/(?:css|js)/\w+\.(?:css|js)", toolbar_html())

    assert actual == [
        "debug_toolbar/css/print.css",
        "debug_toolbar/css/toolbar.css",
        "debug_toolbar/js/toolbar.js",
    ]
