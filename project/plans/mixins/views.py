from django.http import Http404
from django.utils.translation import gettext_lazy as _

from ...core.mixins.views import RouteKwargsUrlMixin


class PlanFormMixin:
    template_name = "plans/plan_form.html"


class PlanQuerySetMixin:
    def get_tall_queryset(self):
        qs = self.service_class(self.request.user).items()

        # the URL's kwargs are the filter: incomes/1999/5/ -> year, income_type_id
        return qs.filter(**self.kwargs)


class PlanObjectMixin(RouteKwargsUrlMixin, PlanQuerySetMixin):
    def get_object(self, queryset=None):
        if obj := self.get_tall_queryset().first():
            return obj

        raise Http404(_("No plans found."))


class PlanDeleteMixin(PlanObjectMixin):
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        self.get_tall_queryset().delete()
        return response
