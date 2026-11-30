from django.db.models import Count, F
from django.db.models.functions import ExtractYear, TruncYear

from ...core.mixins.sum import SumMixin
from ...core.services.model_services import DatedModelService
from .. import models


class BookModelService(SumMixin, DatedModelService):
    def get_queryset(self):
        return models.Book.objects.filter(user=self.user)

    def year(self, year):
        """The Book table of a year: its Open books and the Books finished in it."""
        finished = self.objects.filter(ended__year=year, started__year__lte=year)
        return self.open_books(year) | finished

    def items(self):
        return self.objects

    def finished(self, year=None):
        """
        Returns <QuerySet [{'year': int, 'cnt': int}]>
        """
        qs = self.year_filter(self.objects, year=year, field="ended")

        return (
            qs.exclude(ended__isnull=True)
            .annotate(date=TruncYear("ended"))
            .values("date")
            .annotate(year=ExtractYear(F("date")))
            .annotate(cnt=Count("id"))
            .order_by("year")
            .values("year", "cnt")
        )

    def open_books(self, year):
        """The Open books of a Reading year, in the Book table's order."""
        return self.objects.filter(ended__isnull=True).filter(started__year__lte=year)

    def reading(self, year):
        """
        Returns {'reading': int}
        """
        return self.open_books(year).aggregate(reading=Count("id"))


class BookTargetModelService(DatedModelService):
    def get_queryset(self):
        return models.BookTarget.objects.filter(user=self.user)

    def year(self, year):
        return self.objects.filter(year=year)

    def items(self):
        return self.objects
