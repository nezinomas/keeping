import pytest

from ..utils import render_cotton


@pytest.mark.parametrize("name", ["url", "reset_url"])
def test_a_search_form_without_its_url_fails_loudly(name):
    # the page's own url does not stand in for the form's
    source = '<c-search-form url="/t/" reset_url="/t/" target="#data" />'.replace(
        f' {name}="/t/"', ""
    )

    with pytest.raises(ValueError, match=f"the template value {name} is empty"):
        render_cotton(source, url="/puslapio/", reset_url="/puslapio/")
