import pytest

from .. import views
from ..tabs import TABS


def test_the_tabs_are_these_four():
    assert [tab.name for tab in TABS] == ["index", "periodicity", "history", "data"]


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


@pytest.mark.parametrize("tab", TABS)
def test_resolve_returns_the_named_tab(tab):
    assert TABS.resolve(tab.name, "index") is tab


def test_resolve_unknown_falls_back_to_the_default():
    assert TABS.resolve("nonsense", "index") is TABS["index"]
    assert TABS.resolve("", "index") is TABS["index"]


def test_resolve_takes_the_default_it_is_given():
    assert TABS.resolve("", "data").name == "data"


def test_the_default_tab_is_overview():
    assert views.TabViewMixin.default_tab is TABS["index"]
