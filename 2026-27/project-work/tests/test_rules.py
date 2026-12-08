# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Tests the rules: card values, captures, and the end of a game."""

import random
from itertools import combinations

import pytest

from sweepstone import determine_capture
from sweepstone._game_manager import GlobalStatus, card_value

# From the table in docs/rules.md
RULES_VALUES = {
    1: 1, 2: -4, 3: -3, 4: 8, 5: -5, 6: 6, 7: -7, 8: 16,
    9: 9, 10: 10, 11: -11, 12: 12, 13: -13, 14: 14, 15: 15,
}  # fmt: skip


def capture_by_brute_force(table: set[int], card: int) -> set[int]:
    """Applies the rule of docs/rules.md literally: fewest cards, then smallest."""
    # `combinations` of a sorted list come in lexicographic order
    for size in range(1, len(table) + 1):
        for subset in combinations(sorted(table), size):
            if sum(subset) == card:
                return set(subset) | {card}
    return set()


@pytest.mark.parametrize(("card", "value"), RULES_VALUES.items())
def test_card_values_match_rules(card: int, value: int) -> None:
    assert card_value(card) == value


def test_rules_example() -> None:
    # {1, 9} and {2, 8} both have two cards: {1, 9} has the smallest card
    assert determine_capture({1, 2, 3, 4, 5, 8, 9}, 10) == {1, 9, 10}


def test_no_capture() -> None:
    assert determine_capture({2, 4, 8}, 7) == set()
    assert determine_capture(set(), 7) == set()


def test_fewest_cards_win() -> None:
    # {1, 2, 3} sums to 6 too, but {6} has fewer cards
    assert determine_capture({1, 2, 3, 6}, 6) == {6}


def test_tie_goes_to_smallest_card() -> None:
    # {2, 14, 16} and {5, 6, 21} both sum to 32 with three cards
    table = {2, 5, 6, 8, 14, 16, 21, 29, 33, 34, 35}
    assert determine_capture(table, 32) == {2, 14, 16, 32}


def test_matches_brute_force() -> None:
    rng = random.Random(42)
    for _ in range(3000):
        table = set(rng.sample(range(1, 40), rng.randint(0, 12)))
        card = rng.randint(1, 40)
        assert determine_capture(table, card) == capture_by_brute_force(table, card)


def test_game_is_over_when_both_hands_are_empty() -> None:
    status = GlobalStatus(
        deck={1: 1, 2: -4},
        table=set(),
        hand=(set(), {2}),
        captured=({1}, set()),
        history=[1],
        discarded=set(),
    )
    # The second player still has a card to play
    assert not status.is_over
    status.hand[1].clear()
    assert status.is_over
    assert status.score(0) == 1
