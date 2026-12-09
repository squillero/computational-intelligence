# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""A Sweepstone player based on Perfect-Information Monte Carlo search.

The opponent's hand is hidden, but the cards it may hold are known: all
those that are neither in the player's hand nor already played. On each
turn, the player repeatedly draws a hand for the opponent among them (a
*determinization*), searches the resulting game of perfect information, and
adds up the value of each of its cards over all the draws; when time is up,
it plays the card with the highest total.

The search is a two-player max^n: each side picks the move that maximizes
its own points minus a fraction of the other's. Sweepstone is not zero-sum,
and the ranking counts points, so the player values its own points more
than the opponent's losses. Away from the end of the game the search is
limited in depth, and only the most promising moves are explored at the
inner nodes; near the end, the game is searched exhaustively.
"""

import gc
import random
import time

import sweepstone

type _Hand = frozenset[int]
type _Table = frozenset[int]
type _Gains = tuple[float, float]


class _Timeout(Exception):
    """Raised inside the search when the time for the move is up."""


def _pick(
    numbers: list[int],
    prefix: list[int],
    pool: _Table,
    start: int,
    remainder: int,
    size: int,
) -> list[int] | None:
    """Picks `size` cards of `numbers[start:]` summing to `remainder`.

    Returns the first such cards in ascending order, or `None`. `numbers` is
    sorted, and `prefix[i]` is the sum of its first `i` cards.
    """

    if size == 1:
        # The last card can only be the value still missing
        is_after = start == 0 or remainder > numbers[start - 1]
        return [remainder] if is_after and remainder in pool else None
    total = len(numbers)
    # Even the largest cards are not enough
    if prefix[total] - prefix[total - size] < remainder:
        return None
    for i in range(start, total - size + 1):
        # Even the smallest cards from here on are too much
        if prefix[i + size] - prefix[i] > remainder:
            return None
        if (
            rest := _pick(
                numbers, prefix, pool, i + 1, remainder - numbers[i], size - 1
            )
        ) is not None:
            return [numbers[i], *rest]
    return None


def _captured(table: _Table, card: int) -> list[int]:
    """Returns the cards of `table` that `card` captures, as in the rules.

    The same as `sweepstone.determine_capture`, without the card itself, but
    with no recursive closure: in the package, each call leaves a reference
    cycle behind, which only the garbage collector can free.
    """

    numbers = sorted(c for c in table if c <= card)
    prefix = [0]
    for number in numbers:
        prefix.append(prefix[-1] + number)
    for size in range(1, len(numbers) + 1):
        # The smallest cards are already too much
        if prefix[size] > card:
            break
        if (subset := _pick(numbers, prefix, table, 0, card, size)) is not None:
            return subset
    return []


class Player(sweepstone.Player):
    """Perfect-Information Monte Carlo over a depth-limited max^n search.

    Attributes
    ----------
    TIME_BUDGET : float
        Seconds spent on each move, well below the limit of the competition.
    OWN_WEIGHT_OF_OPPONENT : float
        How much the player cares about the opponent's points: its utility is
        its points minus this fraction of the opponent's.
    MODEL_WEIGHT_OF_OPPONENT : float
        The same fraction, in the model of the opponent used by the search.
    DEPTH : int
        Plies searched, including the root, away from the end of the game.
    WIDTH : int
        Moves explored at each inner node away from the end of the game.
    EXACT_PLIES : int
        When at most these many cards are left in the two hands, the game is
        searched to the end, exploring every move.
    DUMP_PENALTY : float
        In move ordering, the fraction of a card's value lost by leaving it on
        the table (negative for primes, which are good to leave).
    LEAF_WEIGHT : float
        At the horizon, the side to move is credited with this fraction of the
        best capture it could make.
    DEEPEN : bool
        When the opponent's hand is known, search deeper and deeper until time
        is up, instead of stopping at `DEPTH`.
    CACHE_SIZE : int
        The most captures kept in the cache before it is emptied.
    """

    NAME = "Oracle of Phantom Hands"
    AUTHOR = "Claude (Anthropic)"
    POLITO_ID = "s000000"

    TIME_BUDGET = 0.75
    OWN_WEIGHT_OF_OPPONENT = 0.5
    MODEL_WEIGHT_OF_OPPONENT = 0.5
    DEPTH = 4
    WIDTH = 5
    EXACT_PLIES = 10
    DUMP_PENALTY = 0.5
    LEAF_WEIGHT = 0.0
    DEEPEN = True
    CACHE_SIZE = 500_000

    def __init__(self) -> None:
        super().__init__()
        self._rng = random.Random(0x5EED)
        self._captures: dict[tuple[_Table, int], tuple[_Table, int]] = {}
        self._values: dict[int, int] = {}
        self._memo: dict[tuple[_Table, _Hand, _Hand, int, int], _Gains] = {}
        self._width = 0
        self._deadline = 0.0
        # The free-threaded build has no generations: each collection scans
        # every object, the cache included, and may take most of a second. The
        # search creates no reference cycles, so the collector runs only in
        # `game_start`, which has time to spare.
        gc.disable()

    def game_start(self, status: sweepstone.Status) -> None:
        self._captures.clear()
        self._memo = {}
        self._values = dict(status.deck)
        gc.collect()

    def play(self, status: sweepstone.Status) -> int:
        """Plays the card with the best value over many determinizations."""

        self._deadline = time.perf_counter() + self.TIME_BUDGET
        self._values = status.deck
        if len(self._captures) > self.CACHE_SIZE:
            self._captures.clear()

        hand = frozenset(status.hand)
        if len(hand) == 1:
            return next(iter(hand))
        table = frozenset(status.table)
        # Turns alternate, so the history tells who moved first
        my_played = len(status.history) // 2
        opponent_played = len(status.history) - my_played
        opponent_size = len(hand) + my_played - opponent_played
        unknown = sorted(set(status.deck) - hand - set(status.history))

        # The greedy choice, in case no determinization completes in time
        fallback = max(sorted(hand), key=lambda card: self._capture(table, card)[1])

        remaining = len(hand) + opponent_size
        if remaining <= self.EXACT_PLIES:
            depth, width = remaining, len(hand)
        else:
            depth, width = self.DEPTH, self.WIDTH

        # Without discarded cards left unseen, the opponent's hand is known:
        # instead of drawing it again and again, search deeper and deeper
        is_known = len(unknown) == opponent_size
        totals = dict.fromkeys(hand, 0.0)
        samples = 0
        while time.perf_counter() < self._deadline:
            if is_known:
                opponent = frozenset(unknown)
            else:
                opponent = frozenset(self._rng.sample(unknown, opponent_size))
            try:
                values = self._root_values(table, hand, opponent, depth, width)
            except _Timeout:
                break
            samples += 1
            if not is_known:
                for card, value in values.items():
                    totals[card] += value
                continue
            totals = values
            if not self.DEEPEN or depth >= remaining:
                break
            depth += 1

        self._memo = {}
        if samples == 0:
            return fallback
        return max(sorted(hand), key=lambda card: totals[card])

    def _capture(self, table: _Table, card: int) -> tuple[_Table, int]:
        """Returns the table after `card` is played, and the points it takes."""

        key = (table, card)
        if (result := self._captures.get(key)) is None:
            if taken := _captured(table, card):
                values = self._values
                result = (
                    table.difference(taken),
                    values[card] + sum(values[c] for c in taken),
                )
            else:
                result = (table | {card}, 0)
            self._captures[key] = result
        return result

    def _root_values(
        self, table: _Table, hand: _Hand, opponent: _Hand, depth: int, width: int
    ) -> dict[int, float]:
        """Searches one determinization; returns the utility of each card."""

        self._memo = {}
        self._width = width
        weight = self.OWN_WEIGHT_OF_OPPONENT
        result = {}
        for card in hand:
            after, points = self._capture(table, card)
            gains = self._search(after, (hand - {card}, opponent), 1, depth - 1)
            result[card] = gains[0] + points - weight * gains[1]
        return result

    def _search(
        self, table: _Table, hands: tuple[_Hand, _Hand], side: int, depth: int
    ) -> _Gains:
        """Returns the points each side gains from here, with `side` to move.

        A method rather than a closure: a recursive closure would be a
        reference cycle, which only the garbage collector could free.
        """

        if not hands[side]:
            return 0.0, 0.0
        if depth == 0:
            return self._leaf(table, hands[side], side)
        key = (table, hands[0], hands[1], side, depth)
        if (gains := self._memo.get(key)) is not None:
            return gains
        if time.perf_counter() > self._deadline:
            raise _Timeout

        values = self._values
        moves = []
        for card in hands[side]:
            after, points = self._capture(table, card)
            # A capture shrinks the table; any other card stays there
            if len(after) < len(table):
                order = points
            else:
                order = -self.DUMP_PENALTY * values[card]
            moves.append((order, card, after, points))
        moves.sort(reverse=True)
        del moves[self._width :]

        weight = (
            self.OWN_WEIGHT_OF_OPPONENT if side == 0 else self.MODEL_WEIGHT_OF_OPPONENT
        )
        other = 1 - side
        best: _Gains = (0.0, 0.0)
        best_utility = float("-inf")
        for _, card, after, points in moves:
            if side == 0:
                next_hands = (hands[0] - {card}, hands[1])
            else:
                next_hands = (hands[0], hands[1] - {card})
            gains = self._search(after, next_hands, other, depth - 1)
            mine = gains[side] + points
            utility = mine - weight * gains[other]
            if utility > best_utility:
                best_utility = utility
                best = (mine, gains[other]) if side == 0 else (gains[other], mine)
        self._memo[key] = best
        return best

    def _leaf(self, table: _Table, hand: _Hand, side: int) -> _Gains:
        """Estimates the gains beyond the horizon: a share of the best capture."""

        if not self.LEAF_WEIGHT:
            return 0.0, 0.0
        best = max(0, max(self._capture(table, card)[1] for card in hand))
        gain = self.LEAF_WEIGHT * best
        return (gain, 0.0) if side == 0 else (0.0, gain)
