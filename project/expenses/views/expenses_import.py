from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.utils.translation import gettext_lazy
from django.views import View
from django_htmx.http import HttpResponseClientRedirect

from ...core.mixins.kwargs import TodayMixin
from ..forms_import import ReceiptUploadForm, ReviewFormSet, ReviewReceiptForm
from ..receipts.errors import UnreadableReceiptTextError, UnrecognisedReceiptError
from ..receipts.reader import ReceiptReader
from ..receipts.receipt import has_shop_money, totals_agree
from ..services.model_services import ExpenseKeywordModelService
from ..services.month_filter import MonthFilter
from ..services.receipt_import import ReceiptImport

UPLOAD_TEMPLATE = "expenses/includes/import_upload.html"
REVIEW_TEMPLATE = "expenses/includes/import_review.html"

READ_ERRORS = {
    UnrecognisedReceiptError: gettext_lazy(
        "This PDF is not a receipt from a supported shop."
    ),
    UnreadableReceiptTextError: gettext_lazy("The receipt could not be read."),
}


def _render_refused_upload(request, upload_form):
    response = render(request, UPLOAD_TEMPLATE, {"upload_form": upload_form})
    # a receipt read replaces the Review; a refusal leaves the open one
    response["HX-Retarget"] = "#upload"
    response["HX-Reswap"] = "outerHTML"

    return response


def _review_context(
    receipt_form, formset, *, lines_total, receipt_total, shop_money, shop_money_line
):
    return {
        "receipt_form": receipt_form,
        "formset": formset,
        "shop_money": shop_money,
        "has_shop_money": has_shop_money(shop_money),
        "shop_money_line": shop_money_line,
        "lines_total": lines_total,
        "receipt_total": receipt_total,
        "totals_disagree": not totals_agree(
            lines_total=lines_total,
            receipt_total=receipt_total,
            shop_money=shop_money,
        ),
    }


class Import(TodayMixin, View):
    template_name = "expenses/import.html"

    def get(self, request):
        form = ReceiptUploadForm(user=request.user, today=self.today)
        return render(request, self.template_name, {"upload_form": form})

    def post(self, request):
        upload_form = ReceiptUploadForm(
            user=request.user,
            today=self.today,
            data=request.POST,
            files=request.FILES,
        )
        if not upload_form.is_valid():
            return _render_refused_upload(request, upload_form)

        try:
            receipt = ReceiptReader.read(upload_form.cleaned_data["pdf"])
        except tuple(READ_ERRORS) as error:
            upload_form.add_error("pdf", READ_ERRORS[type(error)])
            return _render_refused_upload(request, upload_form)

        return self._render_review(request, receipt, upload_form)

    def _render_review(self, request, receipt, upload_form):
        upload_html = render_to_string(
            UPLOAD_TEMPLATE, {"upload_form": upload_form}, request
        )
        review_html = render_to_string(
            REVIEW_TEMPLATE,
            self._review_context_for(request, receipt, upload_form),
            request,
        )
        return HttpResponse(upload_html + review_html)

    def _review_context_for(self, request, receipt, upload_form):
        date = upload_form.cleaned_data["date"]
        account = upload_form.cleaned_data["account"]
        keywords = ExpenseKeywordModelService(request.user).year(date.year)

        receipt_initial = ReviewReceiptForm.initial_from(receipt, date, account)
        receipt_form = ReviewReceiptForm(
            user=request.user, today=self.today, initial=receipt_initial
        )
        formset = ReviewFormSet(
            initial=ReviewFormSet.initial_from(receipt, keywords),
            shop_money=receipt.shop_money,
            shop_money_line=receipt_initial["shop_money_line"],
            form_kwargs={"user": request.user, "year": date.year},
        )

        return _review_context(
            receipt_form,
            formset,
            lines_total=receipt.lines_total,
            receipt_total=receipt.total,
            shop_money=receipt.shop_money,
            shop_money_line=receipt_initial["shop_money_line"],
        )


class ImportSave(TodayMixin, View):
    def post(self, request):
        receipt_form = ReviewReceiptForm(
            user=request.user, today=self.today, data=request.POST
        )
        receipt_valid = receipt_form.is_valid()
        receipt_data = receipt_form.cleaned_data

        formset = self._formset(request, receipt_form)
        formset_valid = formset.is_valid()

        if not receipt_valid or not formset_valid:
            return self._render_refused(request, receipt_form, formset)

        ReceiptImport.save(
            lines=formset.reviewed_lines(),
            shop_money=receipt_data["shop_money"],
            date=receipt_data["date"],
            account=receipt_data["account"],
            journal=request.user.journal,
        )
        return HttpResponseClientRedirect(MonthFilter.at(receipt_data["date"]).url())

    def _formset(self, request, receipt_form):
        # a refused form holds its valid figures only
        receipt_data = receipt_form.cleaned_data

        return ReviewFormSet(
            data=request.POST,
            shop_money=receipt_data.get("shop_money", 0),
            shop_money_line=receipt_data.get("shop_money_line", 0),
            form_kwargs={"user": request.user, "year": receipt_form.import_year},
        )

    def _render_refused(self, request, receipt_form, formset):
        context = _review_context(
            receipt_form,
            formset,
            lines_total=formset.lines_total(),
            receipt_total=receipt_form.cleaned_data.get("total", 0),
            shop_money=formset.shop_money,
            shop_money_line=formset.drawn_shop_money_line(),
        )
        return render(request, REVIEW_TEMPLATE, context)
