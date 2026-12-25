from django.urls import reverse_lazy
from vanilla import (
    CreateView,
    DeleteView,
    FormView,
    ListView,
    RedirectView,
    TemplateView,
    UpdateView,
)

from ..lib.utils import asked_year, int_or_zero
from .create_update import CreateUpdateMixin
from .delete import DeleteMixin
from .kwargs import FormKwargsMixin
from .queryset import GetQuerysetMixin
from .search import SearchMixin


class CreateViewMixin(FormKwargsMixin, CreateUpdateMixin, CreateView):
    template_name = "core/generic_form.html"
    form_action = "insert"

    def url(self):
        return reverse_lazy(self.url_name)


class ObjectUrlMixin:
    """The view's url for its own object."""

    def url(self):
        return reverse_lazy(self.url_name, kwargs={"pk": self.object.pk})


class RouteKwargsUrlMixin:
    """The view's url under its route's own kwargs."""

    def url(self):
        return reverse_lazy(self.url_name, kwargs=self.kwargs)


class UpdateViewMixin(
    ObjectUrlMixin, FormKwargsMixin, GetQuerysetMixin, CreateUpdateMixin, UpdateView
):
    template_name = "core/generic_form.html"
    form_action = "update"


class DeleteViewMixin(
    ObjectUrlMixin, FormKwargsMixin, GetQuerysetMixin, DeleteMixin, DeleteView
):
    template_name = "core/generic_delete_form.html"


class RedirectViewMixin(RedirectView):
    pass


class TemplateViewMixin(TemplateView):
    pass


class ListViewMixin(GetQuerysetMixin, ListView):
    pass


class LoadToAccountViewMixin(ListViewMixin):
    """A move form's to_account options: the service's Owners open in the
    year asked for, but the from_account."""

    template_name = "core/dropdown.html"

    def get(self, request, *args, **kwargs):
        pk = int_or_zero(request.GET.get("from_account"))
        if not pk:
            return self.render_to_response({"object_list": []})

        service = self.service_class(request.user)
        items = service.items_in(asked_year(request)).exclude(pk=pk)
        return self.render_to_response({"object_list": items})


class FormViewMixin(FormKwargsMixin, FormView):
    template_name = "core/generic_form.html"


class SearchViewMixin(FormKwargsMixin, SearchMixin, TemplateView):
    pass
