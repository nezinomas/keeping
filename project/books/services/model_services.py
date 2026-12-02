from django.db.models import Count
from django.db.models.functions import ExtractYear

from ...core.services.model_services import DatedModelService
from .. import models


class BookModelService(DatedModelService):
    def get_queryset(self):
        return models.Book.objects.filter(user=self.user)

    def year(self, year):
        """The Book table of a year: its Open books and the Books finished in it."""
        finished = self.finished_books(year).filter(started__year__lte=year)
        return self.open_books(year) | finished

    def items(self):
        return self.objects

    def finished(self):
        """Every year's count of Finished books, by the year they ended."""
        return (
            self.objects.exclude(ended__isnull=True)
            .values(year=ExtractYear("ended"))
            .annotate(cnt=Count("id"))
            .order_by("year")
        )

    def finished_books(self, year):
        """The Books finished in a year."""
        return self.objects.filter(ended__year=year)

    def finished_in(self, year) -> int:
        return self.finished_books(year).count()

    def open_books(self, year):
        """The Open books of a Reading year, in the Book table's order."""
        return self.objects.filter(ended__isnull=True).filter(started__year__lte=year)

    def open_count(self, year) -> int:
        return self.open_books(year).count()


class BookTargetModelService(DatedModelService):
    def get_queryset(self):
        return models.BookTarget.objects.filter(user=self.user)

    def year(self, year):
        return self.objects.filter(year=year)

    def items(self):
        return self.objects
