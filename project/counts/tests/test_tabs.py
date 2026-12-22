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


@pytest.mark.parametrize(
    "name, reload_trigger",
    [
        ("index", "reloadIndex"),
        ("periodicity", "reloadPeriodicity"),
        ("history", "reloadHistory"),
        ("data", "reloadData"),
    ],
)
def test_tab_derives_its_trigger(name, reload_trigger):
    assert TABS[name].reload_trigger == reload_trigger
