from ...core.lib.money_cells import CARD_PLACES, CELL_PLACES, amount
from ...core.lib.stat_card import Card, EmptyStatCard, StatCard


def profit_card(title: str, cents: int, note: str) -> Card:
    """A profit or loss in ink, a loss read by its minus; empty at none."""
    if not cents:
        return EmptyStatCard(title)

    return StatCard(title, value=profit(cents), note=note)


def profit(cents: int) -> str:
    """Whole euros, but under 0,50 either way its cents, so it never reads "0": a
    money Card's figure that departs from `CARD_PLACES`."""
    places = CARD_PLACES
    if abs(cents) < 50:
        places = CELL_PLACES
    return amount(cents, places)
