import pytest

from ..tabs import TABS


@pytest.mark.parametrize(
    "name, template_name",
    [
        ("index", "counts/tab_index.html"),
        ("periodicity", "counts/tab_periodicity.html"),
        ("history", "counts/tab_history.html"),
        ("data", "counts/tab_data.html"),
    ],
)
def test_tab_derives_its_template(name, template_name):
    assert TABS[name].template_name == template_name
