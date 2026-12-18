from types import SimpleNamespace

import pytest

from ...mixins.views import (
    CreateViewMixin,
    DeleteViewMixin,
    RouteKwargsUrlMixin,
    UpdateViewMixin,
)


@pytest.mark.parametrize(
    "mixin",
    [
        pytest.param(CreateViewMixin, id="create"),
        pytest.param(UpdateViewMixin, id="update"),
        pytest.param(DeleteViewMixin, id="delete"),
        pytest.param(RouteKwargsUrlMixin, id="route_kwargs"),
    ],
)
def test_a_form_view_naming_no_url_raises(mixin):
    # a default url_name would reverse with these, not fail on a missing stub
    class DummyView(mixin):
        kwargs = {}
        object = SimpleNamespace(pk=1)

    with pytest.raises(
        AttributeError, match="'DummyView' object has no attribute 'url_name'"
    ):
        DummyView().url()
