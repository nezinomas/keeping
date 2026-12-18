from functools import cached_property
from typing import cast
from urllib.parse import urlencode

from django.http import HttpResponse
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from ...core.lib.convert_price import PriceToFloatViewMixin
from ...core.lib.overview_cards import Overview
from ...core.lib.utils import int_or_zero
from ...core.lib.year_boundary import YearBoundary
from ...core.mixins.kwargs import TodayMixin
from ...core.mixins.tabs import TabViewMixin as CoreTabViewMixin
from ...core.mixins.views import (
    CreateViewMixin,
    DeleteViewMixin,
    ListViewMixin,
    SearchViewMixin,
    TemplateViewMixin,
    UpdateViewMixin,
)
from ...users.models import User
from .. import forms
from ..services import search
from ..services.model_services import (
    ExpenseModelService,
    ExpenseNameModelService,
    with_row_urls,
)
from ..services.month_filter import ALL, MonthFilter
from ..tabs import TABS

LARGEST_TYPE_EXPLANATION = _("The expense type with the biggest share of this year")


class SuccessUrlMixin:
    def get_success_url(self):
        return MonthFilter.at(self.object.date).url()


class TabViewMixin(TodayMixin, CoreTabViewMixin):
    tabs = TABS
    default_tab = TABS["index"]
    app_title = _("Expenses")
    page_template = "expenses/index.html"


class TabIndex(TabViewMixin, TemplateViewMixin):
    def get_context_data(self, **kwargs):
        overview = Overview.build(
            ExpenseModelService(self.request.user),
            "expense_type",
            YearBoundary(self.request.user.selected_year(), self.today),
            LARGEST_TYPE_EXPLANATION,
        )

        return {
            **super().get_context_data(**kwargs),
            "cards": overview.cards,
            "chart": overview.chart,
        }


class TabData(TabViewMixin, TemplateViewMixin):
    tab = TABS["data"]

    def get_context_data(self, **kwargs):
        month = MonthFilter.parse(self.kwargs["month"], self.today)
        search_text = self.request.GET.get("search", "")
        params = {"search": search_text}
        if page := self.request.GET.get("page"):
            params["page"] = page

        data_url = reverse("expenses:list", args=[month.value])
        tab_url = month.url()
        items = month.items()
        if search_text:
            query = urlencode(params)
            data_url = f"{reverse('expenses:search')}?{query}"
            tab_url = f"{tab_url}?{query}"
            items = MonthFilter(ALL).items()

        return super().get_context_data(**kwargs) | {
            "month": month,
            "items": items,
            "search": search_text,
            "data_url": data_url,
            # a save reloads the tab at the month and search it shows
            "tab_url": tab_url,
        }


class Lists(TodayMixin, ListViewMixin):
    template_name = "expenses/expense_list.html"

    @cached_property
    def month(self) -> MonthFilter:
        return MonthFilter.parse(self.kwargs["month"], self.today)

    @cached_property
    def user(self) -> User:
        return cast(User, self.request.user)

    def get_queryset(self):
        service = ExpenseModelService(self.user)
        qs = service.year(self.user.selected_year()).filter(**self.month.lookup())

        data = service.expenses_list(qs)

        return with_row_urls(data)

    def get_context_data(self, **kwargs):
        year = self.user.selected_year()
        context = {
            "all_months": self.month.value == ALL,
            "first_day": self.month.first_day(year),
        }
        return super().get_context_data(**kwargs) | context


class New(SuccessUrlMixin, CreateViewMixin):
    form_class = forms.ExpenseForm
    url_name = "expenses:new"
    hx_trigger_form = "reload"
    modal_form_title = _("Expenses")
    template_name = "expenses/expense_form.html"


class Update(SuccessUrlMixin, PriceToFloatViewMixin, UpdateViewMixin):
    service_class = ExpenseModelService
    form_class = forms.ExpenseForm
    url_name = "expenses:update"
    hx_trigger_django = "reload"
    modal_form_title = _("Expenses")
    template_name = "expenses/expense_form.html"


# DeleteView builds its success url before it deletes; the 204 reply discards it
class Delete(SuccessUrlMixin, DeleteViewMixin):
    service_class = ExpenseModelService
    url_name = "expenses:delete"
    modal_form_title = _("Delete expense")


class Search(SearchViewMixin):
    template_name = "expenses/search_list.html"
    search_method = staticmethod(search.search_expenses)
    search_rows = staticmethod(with_row_urls)

    def search_figures(self, qs) -> dict:
        """The foot's sums, and the Cards and chart over every match."""
        totals = search.search_totals(qs)
        series = search.SumSeries.build(qs, self.today)

        return {
            **totals,
            "cards": search.search_cards(totals, series),
            "chart_title": series.title,
            "chart": series.chart,
        }

    def get_context_data(self, **kwargs):
        # a page link of only a query lands on the Duomenys url the search was pushed to
        return super().get_context_data(**kwargs) | {"url": ""}


class LoadExpenseName(ListViewMixin):
    template_name = "core/dropdown.html"

    def get(self, request, *args, **kwargs) -> HttpResponse:
        field = "expense_type"
        if prefix := request.GET.get("prefix", ""):
            field = f"{prefix}-expense_type"

        expense_type_pk = int_or_zero(request.GET.get(field))
        self.object_list = []
        if expense_type_pk:
            year = int_or_zero(request.GET.get("year")) or request.user.selected_year()
            self.object_list = (
                ExpenseNameModelService(request.user)
                .year(year)
                .filter(parent=expense_type_pk)
            )

        return self.render_to_response({"object_list": self.object_list})
