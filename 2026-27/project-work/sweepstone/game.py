# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""The rules of Sweepstone that the players may use."""

from ._minsum import _min_subset_sum

__all__ = ["determine_capture"]


def determine_capture(table: set[int], card: int) -> set[int]:
    """Returns the cards `card` would capture, itself included.

    The captured subset of `table` sums to `card`: it is the one with fewest
    cards, and among those, the one with the smallest card. Returns an empty
    set if `card` captures nothing.
    """

    if capture := _min_subset_sum(table, card):
        return capture | {card}
    return set()
