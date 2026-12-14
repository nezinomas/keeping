import pytest

from ...mixins.views import CreateViewMixin, DeleteViewMixin, UpdateViewMixin


@pytest.mark.parametrize(
    "mixin",
    [
        pytest.param(CreateViewMixin, id="create"),
        pytest.param(UpdateViewMixin, id="update"),
        pytest.param(DeleteViewMixin, id="delete"),
    ],
)
def test_a_form_view_naming_no_url_raises(mixin):
    class DummyView(mixin):
        pass

    with pytest.raises(
        AttributeError, match="'DummyView' object has no attribute 'url_name'"
    ):
        DummyView().url()
