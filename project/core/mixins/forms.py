import contextlib

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from ..lib.date import latest_year, years
from ..lib.form_fields import posted_pk, validate_year_between

CLOSE_BEFORE_ROWS = gettext_lazy(
    "Cannot close before %(year)s: there are records in that year."
)


class UserTodayMixin:
    """The user and today every view's form kwargs carry (`FormKwargsMixin`)."""

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user")
        self.today = kwargs.pop("today")
        super().__init__(*args, **kwargs)


class YearBetweenMixin:
    # needs UserTodayMixin's user and today

    def clean_date(self):
        dt = self.cleaned_data["date"]
        # raised, so no later check reads a date refused for its year
        validate_year_between(dt.year, years(self.user, self.today))

        return dt

    def add_error_unless_year_between(self, field, years_):
        try:
            validate_year_between(self.cleaned_data[field].year, years_)
        except ValidationError as error:
            self.add_error(field, error)


class OneTargetAYearMixin:
    # each form names its target_service: core imports no app

    def clean_year(self):
        year = self.cleaned_data["year"]

        if self.instance.pk:
            return year

        if self.target_service(self.user).year(year).exists():
            msg = _("%(year)s already has a goal.") % {"year": year}
            raise ValidationError(msg)

        return year


class ClosedYearMixin:
    # closed_fields = {field: (message, error field)}; the message may name %(title)s
    # and %(year)s; core names no app.

    def row_year(self) -> int:
        """The posted date's year, else the date it opens with, else the selected
        one; it needs a `date` field and UserTodayMixin's user."""
        # a posted date that is missing or unreadable fails on its own field
        with contextlib.suppress(ValidationError):
            posted = self.data.get(self.add_prefix("date"))
            if dt := self.fields["date"].to_python(posted):
                return dt.year

        # a saved row's, or the date a receipt was uploaded with
        if dt := self.initial.get("date"):
            return dt.year

        return self.user.selected_year()

    def owners_of_row_year(self, field, service):
        """The Owners of `service` open in the row's year, and the one just posted."""
        # a closed Owner just posted stays, so its refusal names its closing year
        posted = service.objects.filter(pk=posted_pk(self, field))
        return service.items_in(self.row_year()) | posted

    def clean(self):
        cleaned = super().clean()
        if dt := cleaned.get("date"):
            self.add_errors_if_closed_before(dt.year)

        return cleaned

    def add_errors_if_closed_before(self, year):
        """`clean` calls it for a dated form; one with a year alone calls it itself."""
        for field, (message, error_field) in self.closed_fields.items():
            value = self.cleaned_data.get(field)
            if not value or not value.closed:
                continue
            if year > value.closed:
                closed = {"title": value.title, "year": value.closed}
                self.add_error(error_field, message % closed)


class CloseNotBeforeRowsMixin:
    # each form names latest_row_year(): core names no app

    def clean_closed(self):
        closed = self.cleaned_data["closed"]
        if not closed:
            return closed

        latest = self.latest_row_year()
        if closed < latest:
            raise ValidationError(CLOSE_BEFORE_ROWS % {"year": latest})

        return closed


class YearNotLaterMixin:
    # needs UserTodayMixin's today

    def clean_date(self):
        dt = self.cleaned_data["date"]

        limit = latest_year(self.today)

        if dt.year > limit:
            raise ValidationError(
                _("Year cannot be later than %(year)s"), params={"year": limit}
            )

        return dt
