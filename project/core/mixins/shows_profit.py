from django.db.models import Q

# A stale worth counts as 0 until a worth dated after the move is entered.
FRESH_WORTH = Q(sold_since_check=0)


class ShowsProfitMixin:
    """A balance row shows a profit when its worth is fresh and not 0, or when it
    holds a sale in its Owner's Close year.

    Its model states, in `closed_in_year`, whether the Owner's Close year is the
    row's year."""

    closed_in_year: Q

    @classmethod
    def shows_profit_q(cls) -> Q:
        """The rows that show a profit; `ShowsProfitManager` reads it into each
        row's `shows_profit`."""
        return (~Q(market_value=0) & FRESH_WORTH) | (cls.closed_in_year & ~Q(sold=0))
