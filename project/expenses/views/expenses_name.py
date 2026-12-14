from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from ...core.mixins.views import CreateViewMixin, UpdateViewMixin
from .. import forms
from ..services.model_services import ExpenseNameModelService


class QuerySetMixin:
    def get_queryset(self):
        return ExpenseNameModelService(self.request.user).items()


class New(CreateViewMixin):
    form_class = forms.ExpenseNameForm
    hx_trigger_django = "reload"
    modal_form_title = _("Expense name")
    url_name = "expenses:name_new"
    success_url = reverse_lazy("expenses:tab_types")


class Update(QuerySetMixin, UpdateViewMixin):
    form_class = forms.ExpenseNameForm
    hx_trigger_django = "reload"
    modal_form_title = _("Expense name")
    url_name = "expenses:name_update"
    success_url = reverse_lazy("expenses:tab_types")
