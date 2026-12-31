import contextlib
from urllib.parse import urlencode

from django import forms
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.translation import gettext as _

from ..accounts.forms import AccountPriceFormMixin
from ..accounts.services.model_services import AccountModelService
from ..core.lib import table_columns
from ..core.lib.form_fields import MoneyField, date_field, pin, posted_pk
from ..core.lib.form_widgets import YearPickerWidget
from ..core.lib.utils import int_or_zero
from ..core.mixins.forms import UserTodayMixin, YearNotLaterMixin
from .models import DEFAULT_QUANTITY, Expense, ExpenseName, ExpenseType
from .services.model_services import (
    ExpenseNameModelService,
    ExpenseTypeModelService,
)


class ExpenseNameChoicesMixin:
    """Needs self.user, set before its methods are called, and names_year()."""

    def _initial_expense_type_pk(self):
        initial = self.get_initial_for_field(
            self.fields["expense_type"], "expense_type"
        )

        return int_or_zero(getattr(initial, "pk", initial))

    def _expense_type_pk(self):
        # a ModelForm's instance reaches here through its initial
        return posted_pk(self, "expense_type") or self._initial_expense_type_pk()

    def _set_expense_name_choices(self, expense_type_pk):
        service = ExpenseNameModelService(self.user)
        qs = service.none()

        if expense_type_pk:
            qs = service.of_type(expense_type_pk, self.names_year())

        self.fields["expense_name"].queryset = qs

    def _set_htmx_attributes(self):
        url = reverse("expenses:load_expense_name")

        params = {}
        if self.prefix:
            params["prefix"] = self.prefix
        names_year = self.names_year()
        if names_year != self.user.selected_year():
            params["year"] = names_year

        if params:
            url = f"{url}?{urlencode(params)}"

        expense_type = self.fields["expense_type"]
        expense_type.widget.attrs["hx-get"] = url
        # self["expense_name"] would cache the BoundField before labels are translated
        name = self.fields["expense_name"].get_bound_field(self, "expense_name")
        expense_type.widget.attrs["hx-target"] = f"#{name.auto_id}"
        expense_type.widget.attrs["hx-trigger"] = "change"


class ExpenseForm(ExpenseNameChoicesMixin, YearNotLaterMixin, AccountPriceFormMixin):
    quantity = forms.IntegerField(min_value=1, initial=DEFAULT_QUANTITY)
    total_sum = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
        error_messages={
            "invalid": forms.FloatField.default_error_messages["invalid"],
            "decimals": MoneyField.default_error_messages["decimals"],
        },
    )

    class Meta:
        model = Expense
        fields = (
            "date",
            "price",
            "quantity",
            "expense_type",
            "expense_name",
            "remark",
            "exception",
            "account",
            "attachment",
        )

    field_order = [
        "date",
        "account",
        "expense_type",
        "expense_name",
        "total_sum",
        "price",
        "quantity",
        "remark",
        "attachment",
        "exception",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._initial_fields_values()
        self._overwrite_account_query()
        self._overwrite_expense_type_query()
        self._set_expense_name_choices(self._expense_type_pk())
        self._set_htmx_attributes()
        self._translate_fields()
        self._set_widgets()
        self._set_price_errors()

    def names_year(self):
        return self.row_year()

    def _set_widgets(self):
        self.fields["price"].widget = forms.TextInput(attrs={"readonly": True})
        self.fields["remark"].widget.attrs["rows"] = 3

    def _set_price_errors(self):
        # nobody types in it: its sum is what was added from the price above it
        message = _("Enter the price.")
        if self.data.get(self.add_prefix("total_sum"), "").strip():
            message = _('The price is not added: press "Add".')

        self.fields["price"].error_messages.update(required=message, min_value=message)

    def _initial_fields_values(self):
        date_field(self.fields["date"], self.user, self.today)

        if self.instance.pk:
            self.initial["price"] = f"{self.initial['price']:.2f}"
            return

        accounts = AccountModelService(self.user).items()
        self.fields["account"].initial = accounts.first()
        self.fields["price"].initial = "0.00"

    def _overwrite_account_query(self):
        self.fields["account"].queryset = self.owners_of_row_year(
            "account", AccountModelService(self.user)
        )

    def _overwrite_expense_type_query(self):
        self.fields["expense_type"].queryset = ExpenseTypeModelService(
            self.user
        ).items()

    def _translate_fields(self):
        self.fields["date"].label = _("Date")
        self.fields["price"].label = _("Full price")
        self.fields["quantity"].label = _("How many")
        self.fields["expense_type"].label = _("Expense type")
        self.fields["expense_name"].label = _("Expense name")
        self.fields["remark"].label = _("Remark")
        self.fields["exception"].label = _("Exception")
        self.fields["account"].label = _("Account")
        self.fields["total_sum"].label = _("Price")
        self.fields["attachment"].label = _("Attachment")

    def clean_exception(self):
        exception = self.cleaned_data["exception"]

        if not exception or "expense_type" not in self.cleaned_data:
            return exception

        expense_type = self.cleaned_data["expense_type"]
        if expense_type.necessary:
            msg = _(
                "The %(title)s is 'Necessary', so it can't be marked as 'Exeption'"
            ) % {"title": expense_type.title}
            raise ValidationError(msg)

        return exception

    def clean_attachment(self):
        image = self.cleaned_data["attachment"]

        with contextlib.suppress(FileNotFoundError):
            if image and image.size > 4 * 1024 * 1024:
                raise ValidationError(_("Image file too large ( > 4Mb )"))

        return image


class ExpenseTypeForm(UserTodayMixin, forms.ModelForm):
    class Meta:
        model = ExpenseType
        fields = ["journal", "title", "necessary"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._overwrite_default_queries()
        self._translate_fields()

    def _overwrite_default_queries(self):
        pin(self.fields["journal"], self.user.journal)

    def _translate_fields(self):
        self.fields["title"].label = _("Title")
        self.fields["necessary"].label = _("Necessary")

    def clean_title(self):
        title = self.cleaned_data["title"]

        if title in table_columns.RESERVED:
            raise ValidationError(_("This title is reserved."))

        return title


class ExpenseNameForm(UserTodayMixin, forms.ModelForm):
    class Meta:
        model = ExpenseName
        fields = ["parent", "title", "valid_for"]

        widgets = {
            "valid_for": YearPickerWidget(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._overwrite_default_queries()
        self._translate_fields()

    def _overwrite_default_queries(self):
        self.fields["parent"].queryset = ExpenseTypeModelService(self.user).items()

    def _translate_fields(self):
        self.fields["parent"].label = _("Expense type")
        self.fields["title"].label = _("Expense name")
        self.fields["valid_for"].label = _("Valid for")
