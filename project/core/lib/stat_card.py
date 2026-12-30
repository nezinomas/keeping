from dataclasses import dataclass

from django.utils.translation import gettext as _

from .money_cells import GAIN, LOSS

EMPTY = "empty"
NEUTRAL = "neutral"
LOW = "low"
MEDIUM = "medium"
HIGH = "high"
IMPROVING = "improving"
WORSENING = "worsening"
# the signs a delta Card can wear; "" is a zero, drawn in ink
SIGNS = (GAIN, LOSS, "")


@dataclass(frozen=True)
class StatCard:
    """A figure, or a word, that stands on its own: no threshold behind it, no
    baseline."""

    title: str
    note: str = ""
    edit_url: str = ""
    edit_label: str = ""

    value: str = ""
    unit: str = ""
    is_word: bool = False
    show_icon = False
    improving = False
    explanation: tuple[str, ...] = ()

    state = NEUTRAL
    delta = ""
    sign = ""


@dataclass(frozen=True)
class EmptyStatCard:
    """A tile with nothing to show, and often the pencil that would fill it."""

    title: str
    note: str = ""
    edit_url: str = ""
    edit_label: str = ""

    value = ""
    unit = ""
    is_word = False
    show_icon = False
    improving = False
    explanation = ()

    state = EMPTY
    delta = ""
    sign = ""


@dataclass(frozen=True)
class ComparisonStatCard:
    """A metric read against a baseline, so its direction is its state."""

    title: str
    note: str = ""
    edit_url = ""
    edit_label = ""

    value: str = ""
    unit: str = ""
    is_word = False
    show_icon = True
    improving: bool = False
    explanation: tuple[str, ...] = ()

    delta = ""
    sign = ""

    @property
    def state(self) -> str:
        return IMPROVING if self.improving else WORSENING


@dataclass(frozen=True)
class LevelStatCard:
    """A metric read against a threshold, which colours it — and optionally
    against a baseline too, which only points its arrow."""

    title: str
    note: str = ""
    edit_url = ""
    edit_label = ""

    value: str = ""
    unit: str = ""
    is_word = False
    show_icon: bool = False
    improving: bool = False
    explanation: tuple[str, ...] = ()

    state: str = NEUTRAL
    delta = ""
    sign = ""


@dataclass(frozen=True)
class DeltaStatCard:
    """A figure read against a plan: the plan in its note, and under it the signed
    distance from it, its `sign` one of `SIGNS`."""

    title: str
    value: str
    note: str
    delta: str
    sign: str

    edit_url = ""
    edit_label = ""
    unit = ""
    is_word = False
    show_icon = False
    improving = False
    explanation = ()

    state = NEUTRAL

    def __post_init__(self):
        if self.sign not in SIGNS:
            raise ValueError(f"sign '{self.sign}' is none of {SIGNS}")


Card = StatCard | EmptyStatCard | ComparisonStatCard | LevelStatCard | DeltaStatCard


def no_records_card(title: str) -> EmptyStatCard:
    """A count with no records behind it: the empty form, never a zero."""
    return EmptyStatCard(title, _("No records"))
