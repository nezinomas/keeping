import logging
from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from functools import cached_property
from urllib.parse import urlencode

from django.db import DatabaseError, transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.views import View
from django_htmx.http import push_url

from ..accounts.services.model_services import AccountModelService
from ..core.lib.filter_line import FilterItem
from ..core.lib.translation import MONTHS, month_name
from ..core.lib.utils import http_htmx_response
from ..core.mixins.formset import FormsetMixin
from ..core.mixins.kwargs import TodayMixin
from ..core.mixins.tabs import TabViewMixin as CoreTabViewMixin
from ..core.mixins.tabs import sorted_tab_urls
from ..core.mixins.views import (
    CreateViewMixin,
    TemplateViewMixin,
)
from ..pensions.services.model_services import PensionTypeModelService
from ..savings.services.model_services import SavingTypeModelService
from . import balance_sources, forms, services
from .lib.span import SPANS, AnySpan
from .services.detailed.shares import with_subtitles
from .services.model_services import (
    AccountWorthModelService,
    PensionWorthModelService,
    SavingWorthModelService,
)
from .tabs import (
    DETAILED_TABS,
    INDEX_TABS,
    MONTH_TABS,
    SUMMARY_TABS,
    MonthTab,
    SummaryTab,
)

logger = logging.getLogger(__name__)


class IndexTabMixin(CoreTabViewMixin):
    tabs = INDEX_TABS
    default_tab = INDEX_TABS["overview"]
    page_template = "bookkeeping/index.html"

    @property
    def app_title(self) -> str:
        return str(self.year)


class TabOverview(TodayMixin, IndexTabMixin, TemplateViewMixin):
    def get_context_data(self, **kwargs):
        user = self.request.user
        index = services.index.load_service(user, self.year, self.today)
        debts = services.index.DebtsTable.load(user)
        wealth = services.wealth.Wealth.load(user, self.year, index.accounts_total)
        marks = services.no_incomes.Marks.of_journal(user.journal)

        return {
            **super().get_context_data(**kwargs),
            "accounts": index.accounts,
            "cash_flow_check": index.check_cash_flow(),
            "refreshed": pop_refreshed(self.request.session),
            "year_strip": index.year_strip(),
            **services.no_incomes.load_service(user, self.today, wealth, marks),
            "cards": index.cards(wealth),
            "forecast": services.forecast.load_service(user, self.year, self.today),
            "debts": debts.debts_context(),
        }


class TabFunds(IndexTabMixin, TemplateViewMixin):
    tab = INDEX_TABS["funds"]

    def get_context_data(self, **kwargs):
        user = self.request.user
        savings = services.savings.load_service(user, self.year)
        pensions = services.pensions.load_service(user, self.year)
        saved_share = services.savings.year_saved_share(user, self.year)

        return {
            **super().get_context_data(**kwargs),
            **services.index.funds_context(savings, pensions, saved_share),
            "refreshed": pop_refreshed(self.request.session),
        }


class TabBalance(TodayMixin, IndexTabMixin, TemplateViewMixin):
    tab = INDEX_TABS["balance"]

    def get_context_data(self, **kwargs):
        user = self.request.user
        index = services.index.load_service(user, self.year, self.today)

        return {
            **super().get_context_data(**kwargs),
            "year": self.year,
            "balance": index.balance_context(),
            "expenses": services.expenses.load_service(
                user, self.year, self.today
            ).table_context(),
        }


class TabCharts(TodayMixin, IndexTabMixin, TemplateViewMixin):
    tab = INDEX_TABS["charts"]

    def get_context_data(self, **kwargs):
        user = self.request.user

        return {
            **super().get_context_data(**kwargs),
            "month_charts": services.index.MonthCharts.load(
                user, self.year, self.today
            ).context(),
            "chart_expenses": services.expenses.load_service(
                user, self.year, self.today
            ).chart_context(),
        }


REFRESHED = "balances-refreshed"


def pop_refreshed(session) -> bool:
    """Whether a refresh committed since the last balance Tab read it; read once."""
    return session.pop(REFRESHED, False)


class RegenerateBalances(View):
    http_method_names = ["post"]

    refresh_tabs = ("accounts", "savings")

    def post(self, request, *args, **kwargs):
        tab = request.POST.get("tab", "")
        if tab not in self.refresh_tabs:
            return HttpResponseBadRequest()

        try:
            with transaction.atomic():
                for sync in (
                    balance_sources.sync_accounts,
                    balance_sources.sync_savings,
                    balance_sources.sync_pensions,
                ):
                    sync(request.user)
        except DatabaseError:
            logger.exception("Balances could not be recalculated")
            return render(
                request, "bookkeeping/includes/check_line_failed.html", {"tab": tab}
            )

        request.session[REFRESHED] = True
        return http_htmx_response("reload")


class AccountsWorthNew(FormsetMixin, CreateViewMixin):
    service_class = AccountWorthModelService
    owner_service_class = AccountModelService
    form_class = forms.AccountWorthForm
    modal_form_title = _("Worth of accounts")
    url = reverse_lazy("bookkeeping:accounts_worth_new")
    hx_trigger_django = "reload"
    balance_sync = staticmethod(balance_sources.sync_accounts)


class SavingsWorthNew(FormsetMixin, CreateViewMixin):
    service_class = SavingWorthModelService
    owner_service_class = SavingTypeModelService
    form_class = forms.SavingWorthForm
    modal_form_title = _("Worth of savings")
    url = reverse_lazy("bookkeeping:savings_worth_new")
    hx_trigger_django = "reload"
    balance_sync = staticmethod(balance_sources.sync_savings)


class PensionsWorthNew(FormsetMixin, CreateViewMixin):
    service_class = PensionWorthModelService
    owner_service_class = PensionTypeModelService
    form_class = forms.PensionWorthForm
    modal_form_title = _("Worth of pensions")
    url = reverse_lazy("bookkeeping:pensions_worth_new")
    hx_trigger_django = "reload"
    balance_sync = staticmethod(balance_sources.sync_pensions)


class MonthTabMixin(TodayMixin, CoreTabViewMixin):
    tabs = MONTH_TABS
    default_tab = MONTH_TABS["days"]
    page_template = "bookkeeping/month.html"
    fragment_template = "bookkeeping/month_fragment.html"

    def get(self, request, *args, **kwargs):
        self.set_month()
        return super().get(request, *args, **kwargs)

    def get_month(self) -> int:
        month = self.request.user.month
        if self.kwargs.get("month", 0) in MONTHS:
            month = self.kwargs["month"]
        return month

    def set_month(self):
        month = self.get_month()
        user = self.request.user
        if month != user.month:
            user.month = month
            user.save(update_fields=["month"])

    @property
    def app_title(self) -> str:
        return month_name(self.request.user.month)

    def page_context(self) -> dict:
        month = self.request.user.month
        return {
            **super().page_context(),
            "month_steps": {
                "before": self.month_step(month - 1),
                "after": self.month_step(month + 1),
            },
        }

    def month_step(self, month: int) -> dict:
        # none past the year's edge: the year changes only in the header
        if month not in MONTHS:
            return {}
        return {
            "name": month_name(month),
            "url": self.tab.url_at(month),
        }

    def tab_url_of(self, tab: MonthTab) -> str:
        # the shown month's own path: a bare one reloads whatever is remembered then
        return tab.url_at(self.request.user.month)


class TabDays(MonthTabMixin, TemplateViewMixin):
    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            **services.month.load_days(
                self.request.user, self.year, self.request.user.month, self.today
            ),
        }


class TabPlan(MonthTabMixin, TemplateViewMixin):
    tab = MONTH_TABS["plan"]

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            **services.month.load_plan(
                self.request.user, self.year, self.request.user.month, self.today
            ),
            # the navbar's month list opens Planas, not its default
            "month_url_name": self.tab.month_url_name,
        }


def _detailed_context(
    user, today: date, category: str, params: Mapping[str, str], type_slug: str = ""
) -> dict:
    """What a Detailed tab and its sorted table both draw from."""
    return {
        "months": services.detailed.MONTHS,
        "sort": services.detailed.SortControl.of(today.month),
        "tables": services.detailed.load_service(
            user,
            category,
            params.get("order", ""),
            type_slug,
            services.detailed.table_orders(params),
        ),
    }


class DetailedTabMixin(TodayMixin, CoreTabViewMixin):
    tabs = DETAILED_TABS
    default_tab = DETAILED_TABS["incomes"]
    app_title = _("Detailed")
    page_template = "bookkeeping/detailed/index.html"
    category = ""

    def get_context_data(self, **kwargs):
        urls = {"sort_url": self.tab.url}
        if order := self.request.GET.get("order"):
            urls = sorted_tab_urls(self.tab, order)

        return {
            **super().get_context_data(**kwargs),
            **urls,
            **_detailed_context(
                self.request.user, self.today, self.category, self.request.GET
            ),
        }


class TabIncomes(DetailedTabMixin, TemplateViewMixin):
    category = "income"


class TabSavings(DetailedTabMixin, TemplateViewMixin):
    tab = DETAILED_TABS["savings"]
    category = "saving"


class TabExpenses(DetailedTabMixin, TemplateViewMixin):
    tab = DETAILED_TABS["expenses"]
    category = "expenses"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        return context | {
            "tables": with_subtitles(context["tables"]),
            # a sort swaps one table alone, so each table on the page holds its order
            "reload_fields": services.detailed.TABLE_ORDER_PREFIX,
        }


class DetailedTable(TodayMixin, TemplateViewMixin):
    template_name = "cotton/detailed_table.html"

    def get_context_data(self, **kwargs):
        detailed = _detailed_context(
            self.request.user,
            self.today,
            self.kwargs["category"],
            self.request.GET,
            self.kwargs.get("type_slug", ""),
        )
        tables = detailed.pop("tables")
        context = super().get_context_data(**kwargs) | detailed

        if tables:
            context |= tables[0]

        return context


class SummaryTabMixin(CoreTabViewMixin):
    tabs = SUMMARY_TABS
    default_tab = SUMMARY_TABS["balance"]
    app_title = _("Charts")
    page_template = "bookkeeping/summary.html"
    fragment_template = "bookkeeping/summary_fragment.html"

    @property
    def span(self) -> AnySpan:
        return self.kwargs["span"]

    def tab_url_of(self, tab: SummaryTab) -> str:
        return tab.url_at(self.span)

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            "spans": [
                FilterItem(span.label, self.tab.url_at(span), span == self.span)
                for span in SPANS
            ],
        }


class SummaryBalance(SummaryTabMixin, TodayMixin, TemplateViewMixin):
    tab = SUMMARY_TABS["balance"]

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            **services.chart_summary.load_service(
                self.request.user, self.today, self.span
            ),
        }


class SummarySaved(SummaryTabMixin, TodayMixin, TemplateViewMixin):
    tab = SUMMARY_TABS["saved"]

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            **services.summary_savings_and_incomes.load_service(
                self.request.user, self.today, self.span
            ),
        }


class SummaryFunds(SummaryTabMixin, TodayMixin, TemplateViewMixin):
    tab = SUMMARY_TABS["funds"]

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            **services.summary_funds.load_service(
                self.request.user, self.today, self.span
            ),
        }


class SummaryExpenses(SummaryTabMixin, TodayMixin, TemplateViewMixin):
    """The Picker and its results; a tick swaps the results alone."""

    tab = SUMMARY_TABS["expenses"]
    results_target = "div#expense-results"

    @cached_property
    def picker(self) -> services.chart_summary_expenses.Picker:
        return services.chart_summary_expenses.Picker.load(self.request.user)

    @cached_property
    def chosen(self) -> list[str]:
        """The `types` values the Picker lists; with no `types`, the six biggest."""
        if "types" not in self.request.GET:
            return self.picker.biggest()
        return self.picker.kept(self.request.GET.getlist("types"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # the open selection rides on the Span items and the reload, not the tab row;
        # none asked and none spent is the bare Tab, which a first expense fills (Q20)
        query = ""
        if self.chosen or "types" in self.request.GET:
            query = "?" + urlencode({"types": self.chosen or [""]}, doseq=True)
        return {
            **context,
            "tab_url": context["tab_url"] + query,
            "spans": [replace(item, url=item.url + query) for item in context["spans"]],
            "picker_url": context["tab_url"],
            **services.chart_summary_expenses.load_service(
                self.request.user, self.today, self.span, self.picker, self.chosen
            ),
        }

    def render_to_response(self, context, **response_kwargs):
        if self.request.htmx.target != self.results_target:
            return super().render_to_response(context, **response_kwargs)

        response = render(
            self.request,
            "bookkeeping/summary/expenses_results.html",
            {**context, "oob": True},
        )
        return push_url(response, context["tab_url"])


class ExpandDayExpenses(TemplateViewMixin):
    template_name = "bookkeeping/includes/expand_day_expenses.html"

    def get_context_data(self, **kwargs):
        obj = services.expand_day.ExpandDayService(
            self.request.user, self.kwargs["date"]
        )

        return super().get_context_data(**kwargs) | obj.context()
