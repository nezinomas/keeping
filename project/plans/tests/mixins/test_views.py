from types import SimpleNamespace

import pytest
from django.http import Http404

from ....incomes.tests.factories import IncomeTypeFactory
from ...mixins.views import PlanDeleteMixin, PlanObjectMixin, PlanQuerySetMixin
from ...models import IncomePlan
from ...services.model_services import IncomePlanModelService
from ..factories import IncomePlanFactory

pytestmark = pytest.mark.django_db


@pytest.fixture(name="plans")
def fixture_plans():
    """The asked type's plans of 1999, made last so `.first()` of all plans differs."""
    salary = IncomeTypeFactory(title="Salary")
    others = [
        IncomePlanFactory(income_type=IncomeTypeFactory(title="Bonus"), year=1999),
        IncomePlanFactory(income_type=salary, year=1998),
    ]
    asked = [
        IncomePlanFactory(income_type=salary, year=1999, month=month)
        for month in (1, 2)
    ]
    return SimpleNamespace(
        asked=asked,
        others=others,
        kwargs={
            "year": 1999,
            "income_type_id": salary.pk,
        },
    )


def _view(mixin, user, kwargs, base=object):
    class DummyView(mixin, base):
        service_class = IncomePlanModelService

    view = DummyView()
    view.request = SimpleNamespace(user=user)
    view.kwargs = kwargs
    return view


def test_plan_queryset_mixin(main_user, plans):
    actual = _view(PlanQuerySetMixin, main_user, plans.kwargs).get_tall_queryset()

    assert list(actual.order_by("month")) == plans.asked


@pytest.mark.parametrize("mixin", [PlanObjectMixin, PlanDeleteMixin])
class TestObjectAndUrlMixins:
    def test_get_object_found(self, main_user, plans, mixin):
        view = _view(mixin, main_user, plans.kwargs)

        assert view.get_object() == plans.asked[0]

    def test_get_object_not_found(self, main_user, plans, mixin):
        view = _view(mixin, main_user, {**plans.kwargs, "year": 2000})

        with pytest.raises(Http404, match="Nieko nerasta."):
            view.get_object()

    def test_url_with_object(self, mixin):
        class DummyView(mixin):
            object = "exists"
            url_name = "plans:income_update"
            kwargs = {"year": 2026, "income_type_id": 5}

        view = DummyView()

        assert str(view.url()) == "/plans/incomes/update/2026/5/"


def test_plan_delete_mixin_post(main_user, plans):
    posted = object()

    class BaseView:
        def post(self, request, *args, **kwargs):
            return posted

    view = _view(PlanDeleteMixin, main_user, plans.kwargs, BaseView)

    response = view.post(view.request, **plans.kwargs)

    assert (response, set(IncomePlan.objects.all())) == (posted, set(plans.others))
