from urllib.parse import urlencode

from django import forms
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.translation import gettext as _

from ..accounts.forms import ACCOUNT_CLOSED
from ..accounts.services.model_services import AccountModelService
from ..core.lib.convert_price import NeverEmptyFormMixin, PriceToCentsFormMixin
from ..core.lib.form_fields import MoneyField, date_field, posted_pk
from ..core.mixins.forms import (
    CLOSE_BEFORE_ROWS,
    ClosedYearMixin,
    UserTodayMixin,
    YearBetweenMixin,
)
from ..savings.forms import FUND_CLOSED
from ..savings.services.model_services import SavingTypeModelService
from .close_rules import CLOSE, KEEP, REOPEN, CloseRule
from .models import SavingChange, SavingClose, Transaction
from .services.close_year import FundCloseYear


def set_to_account_choices(form, service):
    """The row's year's Owners but the move's from_account."""
    to_account = form.fields["to_account"]
    to_account.queryset = service.none()

    if from_pk := posted_pk(form, "from_account") or form.instance.from_account_id:
        owners = form.owners_of_row_year("to_account", service)
        to_account.queryset = owners.exclude(pk=from_pk)


def from_account_loads(form, url):
    """The from_account's change reloads the to_account's options of the row's year from
    `url`."""
    attrs = form.fields["from_account"].widget.attrs
    attrs["hx-get"] = f"{url}?{urlencode({'year': form.row_year()})}"
    attrs["hx-target"] = "#id_to_account"
    attrs["hx-trigger"] = "change"


def set_amount_label(form):
    form.fields["price"].label = _("Amount")


class MoveFieldsMixin(UserTodayMixin):
    """The date, from_account and to_account every move form shares."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._set_move_fields()

    def _set_move_fields(self):
        date_field(self.fields["date"], self.user, self.today)
        self.fields["date"].label = _("Date")
        self.fields["from_account"].label = _("From account")
        self.fields["to_account"].label = _("To account")


class TransactionForm(
    MoveFieldsMixin,
    ClosedYearMixin,
    PriceToCentsFormMixin,
    YearBetweenMixin,
    forms.ModelForm,
):
    closed_fields = {
        "from_account": (ACCOUNT_CLOSED, "date"),
        "to_account": (ACCOUNT_CLOSED, "date"),
    }
    price_fields = ("price",)
    price = MoneyField(min_value=0.01)

    class Meta:
        model = Transaction
        fields = ["date", "from_account", "to_account", "price"]

    field_order = ["date", "from_account", "to_account", "price"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._overwrite_default_queries()
        self._set_htmx_attributes()
        self._translate_fields()

    def _overwrite_default_queries(self):
        account = AccountModelService(self.user)

        self.fields["from_account"].queryset = self.owners_of_row_year(
            "from_account", account
        )
        set_to_account_choices(self, account)

    def _set_htmx_attributes(self):
        from_account_loads(self, reverse("accounts:load"))

    def _translate_fields(self):
        set_amount_label(self)


class CloseFromAccountMixin:
    """Closes or reopens the from-fund with the form's `close` checkbox."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["close"].label = _("Close from account")
        if self.instance.pk:
            self.fields["close"].initial = FundCloseYear.is_closing_move(
                self.instance.from_account_id, self.instance.date
            )

    def clean_close(self):
        close = self.cleaned_data["close"]
        if not {"date", "from_account"} <= self.cleaned_data.keys():
            return close

        if self._close_rule() is not CLOSE:
            return close

        fund = self.cleaned_data["from_account"]
        rows = SavingTypeModelService(self.user)
        closes_in = max(
            self.cleaned_data["date"].year,
            rows.last_move_year_without(fund, self.instance),
        )
        latest = rows.latest_year_but_moves_without(fund, self.instance)
        if latest > closes_in:
            raise ValidationError(CLOSE_BEFORE_ROWS % {"year": latest})

        return close

    def save(self, *args, **kwargs):
        self.instance.close_rule = self._close_rule()

        return super().save(*args, **kwargs)

    def _close_rule(self) -> CloseRule:
        # the box was rendered for the fund it left: on the new one only a tick speaks
        moved = "from_account" in self.changed_data
        box_changed = "close" in self.changed_data

        if self.cleaned_data["close"] and (moved or box_changed):
            return CLOSE

        if moved or not box_changed:
            return KEEP

        return REOPEN


class FundMoveForm(
    MoveFieldsMixin,
    ClosedYearMixin,
    NeverEmptyFormMixin,
    CloseFromAccountMixin,
    PriceToCentsFormMixin,
    YearBetweenMixin,
    forms.ModelForm,
):
    """A Fund sale's or switch's form: the Fund left, the amount, fee and close box."""

    price_fields = ("price", "fee")
    _never_empty = ("fee",)

    price = MoneyField(min_value=0.01)
    fee = MoneyField(min_value=0.01, required=False)
    close = forms.BooleanField(required=False)

    class Meta:
        fields = ["date", "from_account", "to_account", "price", "fee", "close"]

    field_order = Meta.fields

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["from_account"].queryset = self.owners_of_row_year(
            "from_account", SavingTypeModelService(self.user)
        )
        set_amount_label(self)
        self.fields["price"].help_text = _("Amount left after fee")
        self.fields["fee"].label = _("Fees")


class SavingCloseForm(FundMoveForm):
    closed_fields = {
        "from_account": (FUND_CLOSED, "date"),
        "to_account": (ACCOUNT_CLOSED, "date"),
    }

    class Meta(FundMoveForm.Meta):
        model = SavingClose

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["to_account"].queryset = self.owners_of_row_year(
            "to_account", AccountModelService(self.user)
        )


class SavingChangeForm(FundMoveForm):
    closed_fields = {
        "from_account": (FUND_CLOSED, "date"),
        "to_account": (FUND_CLOSED, "to_account"),
    }

    class Meta(FundMoveForm.Meta):
        model = SavingChange

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        set_to_account_choices(self, SavingTypeModelService(self.user))
        from_account_loads(self, reverse("transactions:load_saving_type"))
