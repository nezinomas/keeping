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
    TemplateViewMixin,
    UpdateViewMixin,
)
from ..core.tabs import Tab
from . import services
from .forms import CountForm, CountTypeForm
from .lib.views_helper import CountUrlMixin
from .models import CountType
from .services.cards import HistoryCards, OverviewCards, PeriodicityCards
from .services.counter_life import CounterLife
from .services.model_services import CountModelService, CountTypeModelService
from .tabs import TABS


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
            return redirect("counts:redirect")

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


class New(CountUrlMixin, CreateViewMixin):
    form_class = CountForm
    modal_form_title = _("Record")

    def get_form(self, data=None, files=None, **kwargs):
        kwargs["counter_pk"] = self.kwargs["pk"]
        return super().get_form(data, files, **kwargs)

    def get_hx_trigger_django(self):
        return TABS.resolve(self.kwargs["tab"], "data").reload_trigger

    def url(self):
        tab = TABS.resolve(self.kwargs["tab"], "index").name

        return reverse("counts:new", kwargs={"pk": self.kwargs["pk"], "tab": tab})


class Update(CountUrlMixin, UpdateViewMixin):
    service_class = CountModelService
    form_class = CountForm
    url_name = "counts:update"
    hx_trigger_django = TABS["data"].reload_trigger
    modal_form_title = _("Record")


class Delete(CountUrlMixin, DeleteViewMixin):
    service_class = CountModelService
    url_name = "counts:delete"
    hx_trigger_django = TABS["data"].reload_trigger
    modal_form_title = _("Delete record")


# htmx is redirected to the view's success URL
class HxSuccessRedirectMixin:
    def get_hx_redirect(self):
        return self.get_success_url()


class CounterFormMixin(HxSuccessRedirectMixin):
    form_class = CountTypeForm
    hx_trigger_django = "afterType"
    modal_form_title = pgettext_lazy("counter form", "Counter")

    def get_success_url(self):
        return reverse("counts:index", kwargs={"pk": self.object.pk})


class CounterNew(CounterFormMixin, CreateViewMixin):
    url_name = "counts:type_new"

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
