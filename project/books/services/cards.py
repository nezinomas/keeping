from dataclasses import dataclass

from django.urls import reverse
from django.utils.translation import gettext as _

from ...core.lib.stat_card import Card, EmptyStatCard, StatCard, no_records_card
from ...users.models import User
from ..models import BookTarget
from .model_services import BookModelService, BookTargetModelService


@dataclass
class Cards:
    """The three figures a Reading year reports, as Cards: CONTEXT.md, "Card"."""

    user: User
    year: int

    @classmethod
    def build(cls, user: User, year: int) -> list[Card]:
        return cls(user, year)._cards()

    def _cards(self) -> list[Card]:
        return [self._finished(), self._open(), self._goal()]

    def _finished(self) -> Card:
        return _count_card(
            _("Finished"), BookModelService(self.user).finished_in(self.year)
        )

    def _open(self) -> Card:
        return _count_card(
            _("Reading"), BookModelService(self.user).open_count(self.year)
        )

    def _goal(self) -> Card:
        title = _("Goal")

        try:
            target = BookTargetModelService(self.user).year(self.year).get()
        except BookTarget.DoesNotExist:
            return EmptyStatCard(
                title=title,
                note=_("No goal set"),
                edit_url=reverse("books:target_new"),
                edit_label=_("New goal"),
            )

        return StatCard(
            title=title,
            value=str(target.quantity),
            edit_url=reverse("books:target_update", kwargs={"pk": target.pk}),
            edit_label=_("Update goal"),
        )


def _count_card(title: str, count: int) -> Card:
    if not count:
        return no_records_card(title)

    return StatCard(title=title, value=str(count))
