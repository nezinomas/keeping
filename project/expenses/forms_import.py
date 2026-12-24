from django import forms
from django.core.exceptions import ValidationError
from django.db.backends.base.operations import BaseDatabaseOperations
from django.template.defaultfilters import floatformat
from django.utils.translation import gettext as _

from ..accounts.forms import ACCOUNT_CLOSED
from ..accounts.models import Account
from ..accounts.services.model_services import AccountModelService
from ..core.lib.convert_price import (
    PriceToCentsFormMixin,
    float_to_int_cents,
    int_cents_to_float,
)
from ..core.lib.form_fields import (
    MONEY_MAX,
    MoneyField,
    PreloadedModelChoiceField,
    date_field,
)
from ..core.mixins.forms import ClosedYearMixin, UserTodayMixin, YearNotLaterMixin
from .forms import ExpenseNameChoicesMixin
from .keywords import KEYWORD_MIN_LENGTH, normalise_keyword
from .models import Expense, ExpenseKeyword, ExpenseName, ExpenseType
from .receipts.receipt import ReceiptLine, has_shop_money
from .services.keyword_match import KeywordMatcher
from .services.receipt_import import ReviewedLine
from .services.review_choices import ReviewChoices


class _DatedAccountMixin(UserTodayMixin, YearNotLaterMixin, ClosedYearMixin):
    """The date and the account a Receipt is saved on."""

    closed_fields = {"account": (ACCOUNT_CLOSED, "date")}

    def _limit_account_to_open_in_selected_year(self):
        accounts = AccountModelService(self.user).items()
        self.fields["account"].queryset = accounts
        return accounts


class ReceiptUploadForm(_DatedAccountMixin, forms.Form):
    pdf = forms.FileField()
    date = forms.DateField()
    account = forms.ModelChoiceField(queryset=Account.objects.none())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        accounts = self._limit_account_to_open_in_selected_year()
        date_field(self.fields["date"], self.user, self.today)
        if account := accounts.first():
            self.fields["account"].initial = account
        self._translate_fields()

    def _translate_fields(self):
        self.fields["pdf"].label = _("PDF file")
        self.fields["date"].label = _("Date")
        self.fields["account"].label = _("Account")

    def clean_pdf(self):
        pdf = self.cleaned_data["pdf"]
        if not pdf.name.lower().endswith(".pdf"):
            raise ValidationError(_("Only PDF files can be imported."))

        return pdf


_CENTS_MAX = float_to_int_cents(MONEY_MAX)


class ReviewReceiptForm(_DatedAccountMixin, forms.Form):
    date = forms.DateField()
    account = forms.ModelChoiceField(queryset=Account.objects.none())
    # bounded, as a figure of 28 digits or more cannot be drawn
    total = forms.IntegerField(
        min_value=-_CENTS_MAX, max_value=_CENTS_MAX, widget=forms.HiddenInput()
    )
    shop_money = forms.IntegerField(
        min_value=0, max_value=_CENTS_MAX, widget=forms.HiddenInput()
    )
    shop_money_line = forms.IntegerField(
        min_value=0, required=False, widget=forms.HiddenInput()
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.import_year = self.user.selected_year()
        self._limit_account_to_open_in_selected_year()

    def clean_date(self):
        dt = super().clean_date()
        # kept when the date is refused and leaves cleaned_data
        self.import_year = dt.year
        return dt

    def clean_shop_money_line(self):
        return self.cleaned_data.get("shop_money_line") or 0

    @classmethod
    def initial_from(cls, receipt, date, account) -> dict:
        shop_money_line = 0
        if has_shop_money(receipt.shop_money):
            prices = [line.price for line in receipt.lines]
            shop_money_line = prices.index(max(prices))

        return {
            "date": date,
            "account": account,
            "total": receipt.total,
            "shop_money": receipt.shop_money,
            "shop_money_line": shop_money_line,
        }


# the most a quantity's column holds, the same on every database
_QUANTITY_MAX = BaseDatabaseOperations.integer_field_ranges[
    Expense._meta.get_field("quantity").get_internal_type()
][1]


class KeywordField(forms.CharField):
    """Normalised before `max_length` is read: casefold can lengthen a text."""

    def to_python(self, value):
        return normalise_keyword(super().to_python(value))


class ReviewLineForm(ExpenseNameChoicesMixin, PriceToCentsFormMixin, forms.Form):
    price_fields = ("price",)
    # in cents, kept when `clean` refuses the price; one past the limit counts nought
    # here, and the page's own script adds it up
    typed_price = 0
    title = forms.CharField(required=False)
    amount = forms.IntegerField(required=False, max_value=_QUANTITY_MAX)
    # below as above: the cents of a price past 1e306 overflow, its sign no matter
    price = MoneyField(required=False, min_value=-MONEY_MAX)
    is_deposit = forms.BooleanField(required=False, widget=forms.HiddenInput())
    skip = forms.BooleanField(required=False)
    expense_type = PreloadedModelChoiceField(
        queryset=ExpenseType.objects.none(), required=False
    )
    expense_name = PreloadedModelChoiceField(
        queryset=ExpenseName.objects.none(), required=False
    )
    keyword = KeywordField(
        required=False,
        max_length=ExpenseKeyword._meta.get_field("keyword").max_length,
    )

    _required_fields = (
        "title",
        "amount",
        "price",
        "expense_type",
        "expense_name",
        "keyword",
    )

    def __init__(self, *args, user, year, **kwargs):
        self.user = user
        self.year = year
        if "choices" in kwargs:
            self.choices = kwargs.pop("choices")
        else:
            self.choices = ReviewChoices.load(user, year)
        super().__init__(*args, **kwargs)
        # a formset lets a blank line past the posted INITIAL_FORMS through uncleaned
        self.empty_permitted = False

        self.fields["expense_type"].preload(self.choices.types)
        self._set_expense_name_choices(self._expense_type_pk())
        self._set_htmx_attributes()
        self._translate_fields()

    def names_year(self):
        return self.year

    def _set_expense_name_choices(self, expense_type_pk):
        self.fields["expense_name"].preload(self.choices.names_for(expense_type_pk))

    def _translate_fields(self):
        self.fields["title"].label = _("Product")
        self.fields["amount"].label = _("Quantity")
        self.fields["price"].label = _("Price")
        self.fields["skip"].label = _("Skip")
        self.fields["expense_type"].label = _("Type")
        self.fields["expense_name"].label = _("Title")
        self.fields["keyword"].label = _("Keyword")

    def clean(self):
        cleaned_data = super().clean()
        self.typed_price = cleaned_data.get("price") or 0

        if cleaned_data.get("skip"):
            return self._clean_skipped_row(cleaned_data)

        return self._clean_active_row(cleaned_data)

    def _clean_skipped_row(self, cleaned_data):
        # skipped → valid whatever its other fields hold, even an unparsable one;
        # reviewed_lines() never reads a skipped row's values
        for name in self._required_fields:
            self.errors.pop(name, None)

        return cleaned_data

    def _clean_active_row(self, cleaned_data):
        self._require_fields(cleaned_data)
        self._validate_price(cleaned_data)
        self._validate_amount(cleaned_data)
        self._validate_keyword(cleaned_data)

        return cleaned_data

    def _require_fields(self, cleaned_data):
        for name in self._required_fields:
            if name in self.errors:
                continue
            if cleaned_data.get(name) not in (None, ""):
                continue
            self.add_error(
                name,
                ValidationError(
                    self.fields[name].error_messages["required"], code="required"
                ),
            )

    def _validate_positive(self, cleaned_data, field_name: str, error_msg: str):
        val = cleaned_data.get(field_name)
        if val is None or field_name in self.errors:
            return
        if val <= 0:
            self.add_error(field_name, error_msg)

    def _validate_price(self, cleaned_data):
        self._validate_positive(
            cleaned_data, "price", _("Price must be greater than zero.")
        )

    def _validate_amount(self, cleaned_data):
        self._validate_positive(
            cleaned_data, "amount", _("Quantity must be greater than zero.")
        )

    def _validate_keyword(self, cleaned_data):
        keyword = cleaned_data.get("keyword")
        if not keyword or "keyword" in self.errors:
            return

        if len(keyword) < KEYWORD_MIN_LENGTH:
            self.add_error(
                "keyword",
                _("Keyword must be at least %(min)s characters.")
                % {"min": KEYWORD_MIN_LENGTH},
            )
            return

        title = cleaned_data.get("title") or ""
        if keyword not in title.casefold():
            self.add_error("keyword", _("Keyword must appear in the product title."))


class _ReviewFormSet(forms.BaseFormSet):
    def __init__(self, *args, shop_money, shop_money_line, **kwargs):
        self.shop_money = shop_money
        self.shop_money_line = shop_money_line

        form_kwargs = kwargs["form_kwargs"]
        choices = ReviewChoices.load(form_kwargs["user"], form_kwargs["year"])
        kwargs["form_kwargs"] = form_kwargs | {"choices": choices}

        super().__init__(*args, **kwargs)

    def clean(self):
        if has_shop_money(self.shop_money) and not self._holds_shop_money_line():
            raise ValidationError(_("The Shop money line is not on this receipt."))

        if any(self.errors):
            return

        # read first: a row's error below takes its value out of the row
        lines = [reviewed.line for reviewed in self.reviewed_lines()]
        self._check_duplicate_keywords()
        self._check_shop_money()
        self._check_sums(lines)

    def _check_duplicate_keywords(self):
        by_keyword: dict[str, list[tuple[forms.Form, ExpenseName]]] = {}
        for form in self.forms:
            if form.cleaned_data.get("skip"):
                continue

            by_keyword.setdefault(form.cleaned_data["keyword"], []).append(
                (form, form.cleaned_data["expense_name"])
            )

        for rows in by_keyword.values():
            names = {name for _form, name in rows}
            if len(names) <= 1:
                continue

            for form, _name in rows:
                form.add_error(
                    "keyword",
                    _("The same keyword is used for different expense names."),
                )

    def _check_shop_money(self):
        if not has_shop_money(self.shop_money):
            return

        row = self.forms[self.shop_money_line]
        if row.cleaned_data.get("skip"):
            row.add_error(None, _("Shop money cannot go on a skipped line."))
            return

        if row.cleaned_data["price"] - self.shop_money <= 0:
            row.add_error(
                "price", _("Shop money would leave this price at zero or below.")
            )

    def _check_sums(self, lines: list[ReceiptLine]):
        # the whole receipt's, not each Expense name's: it is one amount on one account
        errors = []
        if sum(line.price for line in lines) > _CENTS_MAX:
            errors.append(
                _("The receipt's sum cannot be more than %(limit)s.")
                % {"limit": floatformat(MONEY_MAX, "0g")}
            )
        if sum(line.amount for line in lines if not line.is_deposit) > _QUANTITY_MAX:
            errors.append(
                _("The receipt's quantity cannot be more than %(limit)s.")
                % {"limit": floatformat(_QUANTITY_MAX, "0g")}
            )
        if errors:
            raise ValidationError(errors)

    def _holds_shop_money_line(self) -> bool:
        return 0 <= self.shop_money_line < len(self.forms)

    def drawn_shop_money_line(self) -> int:
        if not self._holds_shop_money_line():
            return 0

        return self.shop_money_line

    def lines_total(self) -> int:
        return sum(form.typed_price for form in self.forms)

    def reviewed_lines(self) -> tuple[ReviewedLine, ...]:
        lines = []
        for index, form in enumerate(self.forms):
            data = form.cleaned_data
            if data.get("skip"):
                continue

            line = ReceiptLine(
                title=data["title"],
                amount=data["amount"],
                price=data["price"],
                is_deposit=data["is_deposit"],
            )
            lines.append(
                ReviewedLine(
                    line=line,
                    expense_name=data["expense_name"],
                    keyword=data["keyword"],
                    carries_shop_money=(
                        has_shop_money(self.shop_money)
                        and index == self.shop_money_line
                    ),
                )
            )

        return tuple(lines)

    @classmethod
    def initial_from(cls, receipt, keywords) -> list[dict]:
        rows = []
        for line in receipt.lines:
            row = {
                "title": line.title,
                "amount": line.amount,
                "price": int_cents_to_float(line.price),
                "is_deposit": line.is_deposit,
            }
            row |= KeywordMatcher.match(line.title, keywords).initial()
            rows.append(row)

        return rows


ReviewFormSet = forms.formset_factory(ReviewLineForm, formset=_ReviewFormSet, extra=0)
