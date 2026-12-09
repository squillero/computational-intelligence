# Author: GitHub Copilot
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions — see the license for details.

"""A Sweepstone player based on Monte Carlo search."""

import gc
import random
import time

import sweepstone

type _Hand = frozenset[int]
type _Table = frozenset[int]
type _Gains = tuple[float, float]


class _Timeout(Exception):
    pass


def _pick(
    numbers: list[int],
    prefix: list[int],
    pool: _Table,
    start: int,
    remainder: int,
    size: int,
) -> list[int] | None:
    if size == 1:
        is_after = start == 0 or remainder > numbers[start - 1]
        return [remainder] if is_after and remainder in pool else None
    total = len(numbers)
    if prefix[total] - prefix[total - size] < remainder:
        return None
    for i in range(start, total - size + 1):
        if prefix[i + size] - prefix[i] > remainder:
            return None
        if rest := _pick(
            numbers, prefix, pool, i + 1, remainder - numbers[i], size - 1
        ):
            return [numbers[i], *rest]
    return None


def _captured(table: _Table, card: int) -> list[int]:
    numbers = sorted(c for c in table if c <= card)
    prefix = [0]
    for number in numbers:
        prefix.append(prefix[-1] + number)
    for size in range(1, len(numbers) + 1):
        if prefix[size] > card:
            break
        if subset := _pick(numbers, prefix, table, 0, card, size):
            return subset
    return []


class Player(sweepstone.Player):
    NAME = "Celestial Custodian"
    AUTHOR = "GitHub Copilot"
    POLITO_ID = "s000000"

    TIME_BUDGET = 0.75
    DEPTH = 4
    WIDTH = 5
    EXACT_PLIES = 10

    def __init__(self) -> None:
        super().__init__()
        self._rng = random.Random(0xC0B0107)
        self._initial_hand: set[int] = set()
        self._captures: dict[tuple[_Table, int], tuple[_Table, int]] = {}
        self._values: dict[int, int] = {}
        self._memo: dict[tuple[_Table, _Hand, _Hand, int, int], _Gains] = {}
        self._width = 0
        self._deadline = 0.0
        gc.disable()

    def game_start(self, status: sweepstone.Status) -> None:
        self._initial_hand = set(status.hand)
        self._captures.clear()
        self._memo = {}
        self._values = dict(status.deck)
        gc.collect()

    def play(self, status: sweepstone.Status) -> int:
        self._deadline = time.perf_counter() + self.TIME_BUDGET
        self._values = status.deck
        if len(self._captures) > 500_000:
            self._captures.clear()

        hand = frozenset(status.hand)
        if len(hand) == 1:
            return next(iter(hand))
        table = frozenset(status.table)

        unknown = sorted(
            set(status.deck) - hand - set(status.history) - set(status.captured) - table
        )
        own_moves = len(self._initial_hand) - len(hand)
        opponent_moves = len(status.history) - own_moves
        opponent_size = max(0, len(self._initial_hand) - opponent_moves)
        opponent_size = min(opponent_size, len(unknown))

        fallback = max(
            sorted(hand),
            key=lambda card: self._capture(table, card)[1],
        )

        remaining = len(hand) + opponent_size
        depth = remaining if remaining <= self.EXACT_PLIES else self.DEPTH
        width = len(hand) if remaining <= self.EXACT_PLIES else self.WIDTH

        totals = dict.fromkeys(hand, 0.0)
        samples = 0
        while time.perf_counter() < self._deadline:
            opponent = frozenset(
                self._rng.sample(unknown, opponent_size)
                if len(unknown) >= opponent_size
                else unknown
            )
            try:
                values = self._root_values(table, hand, opponent, depth, width)
            except _Timeout:
                break
            samples += 1
            for card, value in values.items():
                totals[card] += value

        self._memo = {}
        if samples == 0:
            return fallback
        return max(sorted(hand), key=lambda card: totals[card])

    def _capture(self, table: _Table, card: int) -> tuple[_Table, int]:
        key = (table, card)
        if (result := self._captures.get(key)) is None:
            if taken := _captured(table, card):
                result = (
                    table.difference(taken),
                    self._values[card] + sum(self._values[c] for c in taken),
                )
            else:
                result = (table | {card}, 0)
            self._captures[key] = result
        return result

    def _root_values(
        self, table: _Table, hand: _Hand, opponent: _Hand, depth: int, width: int
    ) -> dict[int, float]:
        self._memo = {}
        self._width = width
        result = {}
        for card in hand:
            after, points = self._capture(table, card)
            gains = self._search(after, (hand - {card}, opponent), 1, depth - 1)
            result[card] = gains[0] + points - 0.5 * gains[1]
        return result

    def _search(
        self, table: _Table, hands: tuple[_Hand, _Hand], side: int, depth: int
    ) -> _Gains:
        if not hands[side]:
            return 0.0, 0.0
        if depth == 0:
            return 0.0, 0.0
        key = (table, hands[0], hands[1], side, depth)
        if (gains := self._memo.get(key)) is not None:
            return gains
        if time.perf_counter() > self._deadline:
            raise _Timeout

        moves = []
        for card in hands[side]:
            after, points = self._capture(table, card)
            order = points if len(after) < len(table) else -0.5 * self._values[card]
            moves.append((order, card, after, points))
        moves.sort(reverse=True)
        del moves[self._width :]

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
            utility = mine - 0.5 * gains[other]
            if utility > best_utility:
                best_utility = utility
                best = (mine, gains[other]) if side == 0 else (gains[other], mine)
        self._memo[key] = best
        return best
