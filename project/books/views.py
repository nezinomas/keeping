from functools import cached_property
from typing import cast

from django.urls import reverse, reverse_lazy
from django.utils.translation import gettext_lazy as _
from vanilla import GenericModelView

from ..core.lib.paginator import CountlessPaginator
from ..core.lib.utils import http_htmx_response
from ..core.mixins.kwargs import TodayMixin
from ..core.mixins.queryset import GetQuerysetMixin
from ..core.mixins.search import PER_PAGE
from ..core.mixins.tabs import TabViewMixin as CoreTabViewMixin
from ..core.mixins.views import (
    CreateViewMixin,
    DeleteViewMixin,
    ListViewMixin,
    SearchViewMixin,
    TemplateViewMixin,
    UpdateViewMixin,
)
from ..users.models import User
from . import forms, services
from .services.model_services import BookModelService, BookTargetModelService
from .services.search import search_books
from .tabs import ALL_RECORDS, TABS, YEAR

# the form cannot know the open scope; an htmx save reloads the tab instead
SAVED_URL = reverse_lazy("books:list", kwargs={"scope": YEAR})


def _user(view) -> User:
    return cast(User, view.request.user)


class TabViewMixin(CoreTabViewMixin):
    tabs = TABS
    default_tab = TABS["index"]
    app_title = _("Books")
    page_template = "books/index.html"


class TabIndex(TabViewMixin, TemplateViewMixin):
    def get_context_data(self, **kwargs):
        user = _user(self)
        chart = services.ChartFinished(services.ChartFinishedData(user))

        return {
            **super().get_context_data(**kwargs),
            "cards": services.Cards.build(user, user.selected_year()),
            "chart": chart.context(),
        }


class Lists(ListViewMixin):
    template_name = "books/book_list.html"

    @cached_property
    def service(self) -> BookModelService:
        return BookModelService(_user(self))

    def get_queryset(self):
        if self.scope == ALL_RECORDS:
            return self.service.objects
        return self.service.year(_user(self).selected_year())

    @property
    def scope(self) -> str:
        scope = YEAR
        if self.kwargs["scope"] == ALL_RECORDS:
            scope = ALL_RECORDS
        return scope

    def get_context_data(self, **kwargs):
        total = self.object_list.count()
        paginator = CountlessPaginator(
            query=self.object_list, total_records=total, per_page=PER_PAGE
        )
        page_obj, paginator_object = paginator.paging(self.request.GET.get("page", 1))

        context = {
            "object_list": page_obj,
            "url": reverse("books:list", kwargs={"scope": self.scope}),
            "scope": self.scope,
            "all_records": self.scope == ALL_RECORDS,
            "countdown_from": total - page_obj.start_index() + 1,
            "paginator_object": paginator_object,
        }

        return super().get_context_data(**kwargs) | context


class TabData(TabViewMixin, Lists):
    tab = TABS["data"]

    def get_context_data(self, **kwargs):
        user = _user(self)
        tab_url = reverse("books:tab_data", kwargs={"scope": self.scope})
        # the Reading year's, whatever the scope: All records widens the table alone
        shelf = self.service.open_books(user.selected_year())
        return super().get_context_data(**kwargs) | {
            "tab_url": tab_url,
            "reading_shelf": shelf,
        }


class New(CreateViewMixin):
    form_class = forms.BookForm
    url_name = "books:new"
    hx_trigger_django = "reload"
    modal_form_title = _("New book")
    success_url = SAVED_URL


class Update(UpdateViewMixin):
    service_class = BookModelService
    form_class = forms.BookForm
    url_name = "books:update"
    hx_trigger_django = "reload"
    modal_form_title = _("Update book")
    success_url = SAVED_URL


class Delete(DeleteViewMixin):
    service_class = BookModelService
    url_name = "books:delete"
    modal_form_title = _("Delete book")
    success_url = SAVED_URL


class Finish(TodayMixin, GetQuerysetMixin, GenericModelView):
    http_method_names = ["post"]
    service_class = BookModelService

    def post(self, request, *args, **kwargs):
        book = self.get_object()
        if book.ended is None:
            book.ended = self.today
            book.save(update_fields=["ended"])
        return http_htmx_response()


class FinishUndo(TodayMixin, GetQuerysetMixin, GenericModelView):
    http_method_names = ["post"]
    service_class = BookModelService

    def post(self, request, *args, **kwargs):
        book = self.get_object()
        if book.ended == self.today:
            book.ended = None
            book.save(update_fields=["ended"])
        return http_htmx_response("reload")


class Search(SearchViewMixin):
    template_name = "books/book_list.html"
    search_method = staticmethod(search_books)


class TargetNew(CreateViewMixin):
    hx_trigger_django = "reload"
    form_class = forms.BookTargetForm
    url_name = "books:target_new"
    modal_form_title = _("New goal")


class TargetUpdate(UpdateViewMixin):
    service_class = BookTargetModelService
    hx_trigger_django = "reload"
    form_class = forms.BookTargetForm
    url_name = "books:target_update"
    modal_form_title = _("Update goal")
