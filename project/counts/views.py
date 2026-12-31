from functools import cached_property

from django.db.models import Min
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext, pgettext_lazy

from ..core.mixins.kwargs import TodayMixin
from ..core.mixins.tabs import TabViewMixin as CoreTabViewMixin
from ..core.mixins.views import (
    CreateViewMixin,
    DeleteViewMixin,
    ListViewMixin,
    RedirectViewMixin,
    RouteKwargsUrlMixin,
    TemplateViewMixin,
    UpdateViewMixin,
)
from ..core.nav_sections import NAV_SECTIONS
from ..core.tabs import Tab
from ..users.redirects import redirect_the_browser
from . import services
from .forms import CountForm, CountTypeForm
from .lib.views_helper import CountUrlMixin
from .models import CountType
from .services.cards import HistoryCards, OverviewCards, PeriodicityCards
from .services.counter_life import CounterLife
from .services.model_services import CountModelService, CountTypeModelService
from .tabs import TABS


def is_asked_from_a_counters_page(request) -> bool:
    # None with no header or from another origin
    page = request.htmx.current_url_abs_path or ""

    return page.startswith(reverse("counts:redirect"))


class Redirect(RedirectViewMixin):
    def get_redirect_url(self, *args, **kwargs):
        if counter := CountTypeModelService(self.request.user).objects.first():
            return reverse("counts:index", kwargs={"pk": counter.pk})

        return reverse("counts:empty")


class Empty(TemplateViewMixin):
    template_name = "counts/empty.html"

    def get(self, request, *args, **kwargs):
        if CountTypeModelService(request.user).objects.exists():
            return redirect("counts:redirect")

        return super().get(request, *args, **kwargs)


class Menu(TemplateViewMixin):
    """The Counters in the main menu, drawn anew over an open page's."""

    template_name = "counts/menu.html"

    def get_context_data(self, **kwargs):
        # this address would light *Kiek* on every page
        nav_active = frozenset()
        if is_asked_from_a_counters_page(self.request):
            nav_active = frozenset({"counts"})

        return {
            **super().get_context_data(**kwargs),
            "section": next(s for s in NAV_SECTIONS if s.key == "counts"),
            "nav_active": nav_active,
        }


class TabViewMixin(TodayMixin, CoreTabViewMixin):
    tabs = TABS
    default_tab = TABS["index"]
    page_template = "counts/index.html"

    def get_object(self) -> CountType:
        return CountTypeModelService(self.request.user).objects.get(
            pk=self.kwargs["pk"]
        )

    def dispatch(self, request, *args, **kwargs):
        try:
            self.object = self.get_object()
        except CountType.DoesNotExist:
            return redirect_the_browser(request, reverse("counts:redirect"))

        return super().dispatch(request, *args, **kwargs)

    # every counts route belongs to one Counter, so a tab's url needs its pk
    def tab_url_of(self, tab: Tab) -> str:
        return reverse(tab.url_name, kwargs={"pk": self.object.pk})

    # core's page title names the app; a Counter's page names the Counter
    @property
    def app_title(self) -> str:
        return self.object.title

    def page_context(self) -> dict:
        return {**super().page_context(), "object": self.object}

    def _life(self) -> CounterLife:
        return CounterLife.read(
            self.request.user,
            self.object.slug,
            self.year,
            self.today,
        )


class TabIndex(TabViewMixin, TemplateViewMixin):
    def get_context_data(self, **kwargs):
        life = self._life()

        return {
            **super().get_context_data(**kwargs),
            **services.index.load_index_service(life),
            "cards": OverviewCards.build(life),
        }


class TabPeriodicity(TabViewMixin, TemplateViewMixin):
    tab = TABS["periodicity"]

    def get_context_data(self, **kwargs):
        life = self._life()

        return {
            **super().get_context_data(**kwargs),
            **services.index.load_periodicity_service(life),
            "cards": PeriodicityCards.build(life),
        }


class TabData(TabViewMixin, ListViewMixin):
    tab = TABS["data"]

    def get_queryset(self):
        return CountModelService(self.request.user).counter_year(
            self.year, self.object.slug
        )


class TabHistory(TabViewMixin, TemplateViewMixin):
    tab = TABS["history"]

    def get_context_data(self, **kwargs):
        life = self._life()

        return {
            **super().get_context_data(**kwargs),
            **services.index.load_history_service(life),
            "cards": HistoryCards.build(life),
        }


class New(CountUrlMixin, RouteKwargsUrlMixin, CreateViewMixin):
    form_class = CountForm
    url_name = "counts:new"
    hx_trigger_django = "reload"
    modal_form_title = _("Record")

    def get_form(self, data=None, files=None, **kwargs):
        kwargs["counter_pk"] = self.kwargs["pk"]
        return super().get_form(data, files, **kwargs)


class Update(CountUrlMixin, UpdateViewMixin):
    service_class = CountModelService
    form_class = CountForm
    url_name = "counts:update"
    hx_trigger_django = "reload"
    modal_form_title = _("Record")


class Delete(CountUrlMixin, DeleteViewMixin):
    service_class = CountModelService
    url_name = "counts:delete"
    modal_form_title = _("Delete record")


# htmx is redirected to the view's success URL
class HxSuccessRedirectMixin:
    def get_hx_redirect(self):
        return self.get_success_url()


class CounterFormMixin(HxSuccessRedirectMixin):
    form_class = CountTypeForm
    modal_form_title = pgettext_lazy("counter form", "Counter")

    def get_success_url(self):
        return reverse("counts:index", kwargs={"pk": self.object.pk})


class CounterNew(CounterFormMixin, CreateViewMixin):
    url_name = "counts:type_new"
    # templates/base.html fetches the main menu's Counters on it
    hx_trigger_form = "afterType"

    # added from another app's page, a Counter leaves it open: it may hold a receipt
    # under review
    def get_hx_redirect(self):
        counts_root = reverse("counts:redirect")
        # None with no header or from another origin: the new Counter opens
        page = self.request.htmx.current_url_abs_path or counts_root

        if not page.startswith(counts_root):
            return ""

        return super().get_hx_redirect()


class CounterUpdate(CounterFormMixin, UpdateViewMixin):
    service_class = CountTypeModelService
    url_name = "counts:type_update"


class CounterDelete(HxSuccessRedirectMixin, DeleteViewMixin):
    service_class = CountTypeModelService
    url_name = "counts:type_delete"
    hx_trigger_django = "afterType"
    modal_form_title = pgettext_lazy("counter form", "Delete counter")
    # a deleted Counter has no address left: the first Counter left, or the empty page
    success_url = reverse_lazy("counts:redirect")

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            "delete_warning": self._warning(),
            "delete_confirm": self.object.title,
            "delete_confirm_label": _("Type the counter's title to confirm"),
        }

    # vanilla's post() reads get_object() again after ours checked the title
    @cached_property
    def counter(self) -> CountType:
        return super().get_object()

    def get_object(self) -> CountType:
        return self.counter

    # a disabled button is a speed bump; the refusal has to be the server's
    def post(self, *args, **kwargs):
        self.object = self.get_object()

        if self.request.POST.get("confirm", "") != self.object.title:
            return self.render_to_response(self.get_context_data())

        return super().post(*args, **kwargs)

    def _warning(self) -> str:
        records = CountModelService(self.request.user).counter_items(self.object.slug)
        first = records.aggregate(first=Min("date"))["first"]

        if not first:
            return ""

        count = records.count()
        return ngettext(
            "Deleting %(counter)s also deletes %(count)s record made since %(year)s.",
            "Deleting %(counter)s also deletes %(count)s records made since %(year)s.",
            count,
        ) % {
            "counter": self.object.title,
            "count": count,
            "year": first.year,
        }
