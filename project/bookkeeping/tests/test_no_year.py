import pytest

from ...core.tests.utils import view_for
from .. import services
from ..services.detailed.providers import DetailedDataProvider
from ..views import TabBalance, TabCharts, TabDays, TabFunds, TabOverview, TabPlan

pytestmark = pytest.mark.django_db


def _tab_view(view_class):
    def read(rf, user):
        return view_for(rf, user, view_class).get_context_data()

    return read


@pytest.mark.parametrize(
    "read",
    [
        pytest.param(_tab_view(TabOverview), id="overview_tab"),
        pytest.param(_tab_view(TabFunds), id="funds_tab"),
        pytest.param(_tab_view(TabBalance), id="balance_tab"),
        pytest.param(_tab_view(TabCharts), id="charts_tab"),
        pytest.param(
            lambda rf, u: services.detailed.load_service(u, "income"),
            id="detailed_service",
        ),
        pytest.param(lambda rf, u: DetailedDataProvider(u), id="detailed_provider"),
        pytest.param(_tab_view(TabDays), id="month_days_tab"),
        pytest.param(_tab_view(TabPlan), id="month_plan_tab"),
    ],
)
def test_a_user_with_no_year_raises(main_user, rf, read):
    main_user.year = None

    with pytest.raises(ValueError, match="has no year"):
        read(rf, main_user)
