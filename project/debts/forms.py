from functools import partial

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from ..accounts.forms import AccountPriceFormMixin
from ..accounts.services.model_services import AccountModelService
from ..core.lib.convert_price import float_to_int_cents
from ..core.lib.form_fields import date_field, pin
from ..core.mixins.forms import YearBetweenMixin
from . import models
from .services.model_services import DebtModelService, DebtReturnModelService

CANT_CLOSE = gettext_lazy("You can't close a debt that hasn't been returned.")


class DebtFormMixin(YearBetweenMixin, AccountPriceFormMixin):
    def __init__(self, *args, **kwargs):
        self.debt_type = kwargs.pop("debt_type")

        super().__init__(*args, **kwargs)

        self.remark_field_settings()
        self.date_field_settings()
        self.account_field_settings()
        self.translations()

    def remark_field_settings(self):
        self.fields["remark"].widget.attrs["rows"] = 3

    def date_field_settings(self):
        date_field(self.fields["date"], self.user, self.today)

    def account_field_settings(self):
        accounts = self.owners_of_row_year("account", AccountModelService(self.user))

        if account := accounts.first():
            self.fields["account"].initial = account
        self.fields["account"].queryset = accounts

    def translations(self):
        self.fields["date"].label = _("Date")
        self.fields["account"].label = _("Account")
        self.fields["price"].label = _("Sum")
        self.fields["remark"].label = _("Remark")


class DebtForm(DebtFormMixin):
    class Meta:
        model = models.Debt
        fields = ["journal", "date", "name", "price", "closed", "account", "remark"]

    field_order = ["date", "account", "name", "price", "remark", "closed"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if not self.instance.pk:
            self.instance.debt_type = self.debt_type

        pin(self.fields["journal"], self.user.journal)

    def translations(self):
        super().translations()

        self.fields["name"].label = models.OTHER_PARTY[self.debt_type]
        self.fields["closed"].label = _("Returned")

    def clean(self):
        cleaned_data = super().clean()

        self._check_date(cleaned_data)
        self._check_name_unique(cleaned_data)
        self._check_close(cleaned_data)
        self._check_price(cleaned_data)

        return cleaned_data

    def _check_date(self, cleaned_data):
        if self.instance.pk is None:
            return

        if "date" not in cleaned_data:
            return

        returns = DebtReturnModelService(self.user, self.debt_type).items()
        earlier = returns.filter(debt=self.instance, date__lt=cleaned_data["date"])
        if earlier.exists():
            self.add_error("date", _("The date is later than the debt's first return."))

    def _check_name_unique(self, cleaned_data):
        name = cleaned_data.get("name")

        if cleaned_data.get("closed"):
            return

        # an open Debt keeps a name it already shares; a Closed one reopening does not
        if name == self.instance.name and not self.instance.closed:
            return

        taken = DebtModelService(self.user, self.debt_type).items().filter(name=name)
        if taken.exclude(pk=self.instance.pk).exists():
            self.add_error("name", _("The name must be unique."))

    def _check_close(self, cleaned_data):
        if not cleaned_data.get("closed"):
            return

        if not self.instance.pk:
            self.add_error("closed", CANT_CLOSE)
            return

        # an invalid price already has its field error and nothing to compare
        if "price" not in cleaned_data:
            return

        if self.instance.returned != cleaned_data["price"]:
            self.add_error("closed", CANT_CLOSE)

    def _check_price(self, cleaned_data):
        if not self.instance.pk or "price" not in cleaned_data:
            return

        if cleaned_data["price"] < self.instance.returned:
            self.add_error(
                "price", _("The debt can't be less than what has been returned.")
            )


class DebtReturnForm(DebtFormMixin):
    class Meta:
        model = models.DebtReturn
        fields = ["date", "price", "remark", "account", "debt"]

    field_order = ["date", "account", "debt", "price", "remark"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.debt_field_settings()

    def debt_field_settings(self):
        self.fields["debt"].queryset = DebtModelService(
            self.user, self.debt_type
        ).open_items()

    def translations(self):
        super().translations()

        self.fields["debt"].label = models.OTHER_PARTY[self.debt_type]

    def clean_price(self):
        price = self.cleaned_data["price"]
        debt = self.cleaned_data.get("debt")

        if not debt:
            return price

        returns = DebtReturnModelService(self.user, self.debt_type)
        returned_on = returns.total_returned_for_debt
        if self.instance.pk:
            returned_on = partial(
                returns.total_returned_for_debt_but, debt_return=self.instance
            )
        returned = returned_on(debt)

        # euros here: PriceToCentsFormMixin converts the field later, in clean()
        if float_to_int_cents(price) > debt.price - returned:
            msg = _("The amount due exceeds the debt.")
            raise ValidationError(msg)

        return price

    def clean(self):
        cleaned_data = super().clean()

        date = cleaned_data.get("date")
        debt = cleaned_data.get("debt")
        if debt and date and date < debt.date:
            self.add_error("date", _("The date preceding the debt's date."))

        return cleaned_data
