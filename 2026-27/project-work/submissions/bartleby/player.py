# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""A Sweepstone player based on minimax with alpha-beta pruning.

The opponent's hand is hidden, so the player assumes the worst: that the
opponent holds every card that is neither in the player's hand nor already
played, the discarded ones included, and that it may play any of them. The
opponent still plays only as many cards as it has left in the real game.

The search is a zero-sum minimax on the difference between the points the
player captures from now on and those the opponent captures. It deepens one
ply at a time, and stops when the CPU time spent on the move reaches
`CPU_BUDGET`, or when the whole game has been searched.
"""

import time

import sweepstone

type _Table = frozenset[int]
type _Hand = frozenset[int]


class _Timeout(Exception):
    """Raised inside the search when the CPU time for the move is up.

    Attributes
    ----------
    best : int | None
        At the root, the best card fully searched at the current depth, if any.
    """

    def __init__(self, best: int | None = None) -> None:
        super().__init__()
        self.best = best


class Player(sweepstone.Player):
    """Iterative-deepening minimax with alpha-beta pruning.

    Attributes
    ----------
    CPU_BUDGET : float
        Seconds of CPU time spent on each move.
    CHECK_EVERY : int
        Nodes expanded between two checks of the CPU time.
    """

    NAME = "Bartleby the Scrivener"
    AUTHOR = "Giovanni Squillero"
    POLITO_ID = "d3584"

    CPU_BUDGET = 1.5
    CHECK_EVERY = 64

    def __init__(self) -> None:
        super().__init__()
        self._values: dict[int, int] = {}
        self._captures: dict[tuple[_Table, int], tuple[_Table, int]] = {}
        self._deadline = 0.0
        self._nodes = 0

    def game_start(self, status: sweepstone.Status) -> None:
        self._values = dict(status.deck)

    def play(self, status: sweepstone.Status) -> int:
        """Plays the card with the best minimax value at the deepest depth."""

        self._deadline = time.process_time() + self.CPU_BUDGET
        self._nodes = 0
        # Tables seldom come back in later moves: a small cache also keeps the
        # garbage collector quick, as its pauses count in the time of the move
        self._captures.clear()

        hand = frozenset(status.hand)
        if len(hand) == 1:
            return next(iter(hand))
        table = frozenset(status.table)
        opponent = frozenset(status.deck) - hand - frozenset(status.history)
        # Both players start with the same number of cards and alternate: if
        # the opponent moved first in this game, it has one card fewer left
        opponent_moves = len(hand) - len(status.history) % 2
        remaining = len(hand) + opponent_moves

        # Before any search, the card with the best immediate capture
        moves = sorted(hand, key=lambda card: -self._capture(table, card)[1])
        best = moves[0]
        depth = 1
        while depth <= remaining:
            try:
                best, values = self._search_root(
                    table, hand, opponent, opponent_moves, moves, depth
                )
            except _Timeout as timeout:
                # The first move was the best of the previous depth: a move
                # found better at this depth, before the time ran out, is
                if timeout.best is not None:
                    best = timeout.best
                break
            # The next depth explores the best moves first
            moves = sorted(moves, key=lambda card: -values[card])
            depth += 1
        return best

    def _search_root(
        self,
        table: _Table,
        hand: _Hand,
        opponent: _Hand,
        opponent_moves: int,
        moves: list[int],
        depth: int,
    ) -> tuple[int, dict[int, float]]:
        """Searches `depth` plies; returns the best card and each card's value.

        On a timeout, raises `_Timeout` with the best card fully searched so
        far, if any.
        """

        values: dict[int, float] = {}
        best, alpha = None, float("-inf")
        for card in moves:
            after, points = self._capture(table, card)
            try:
                value = points + self._minimax(
                    after,
                    hand - {card},
                    opponent,
                    opponent_moves,
                    False,
                    depth - 1,
                    alpha - points,
                    float("inf"),
                )
            except _Timeout:
                raise _Timeout(best) from None
            values[card] = value
            if value > alpha:
                best, alpha = card, value
        # Cards pruned by the bound above are no better than `alpha`
        return best, values

    def _minimax(
        self,
        table: _Table,
        hand: _Hand,
        opponent: _Hand,
        opponent_moves: int,
        is_mine: bool,
        depth: int,
        alpha: float,
        beta: float,
    ) -> float:
        """Returns my points minus the opponent's, from here on, in `depth` plies.

        `is_mine` tells whose turn it is; `opponent_moves` is how many cards
        the opponent has still to play. Fails soft within `alpha` and `beta`.
        """

        if depth == 0 or (not hand and opponent_moves == 0):
            return 0.0
        self._nodes += 1
        if self._nodes % self.CHECK_EVERY == 0 and time.process_time() > self._deadline:
            raise _Timeout

        if is_mine:
            if not hand:
                # The opponent is the only one left to play
                return self._minimax(
                    table, hand, opponent, opponent_moves, False, depth, alpha, beta
                )
            best = float("-inf")
            for card in self._ordered(table, hand):
                after, points = self._capture(table, card)
                value = points + self._minimax(
                    after,
                    hand - {card},
                    opponent,
                    opponent_moves,
                    False,
                    depth - 1,
                    alpha - points,
                    beta - points,
                )
                best = max(best, value)
                alpha = max(alpha, value)
                if alpha >= beta:
                    break
            return best

        if opponent_moves == 0:
            # Only the player is left to play
            return self._minimax(
                table, hand, opponent, opponent_moves, True, depth, alpha, beta
            )
        best = float("inf")
        for card in self._ordered(table, opponent):
            after, points = self._capture(table, card)
            value = -points + self._minimax(
                after,
                hand,
                opponent - {card},
                opponent_moves - 1,
                True,
                depth - 1,
                alpha + points,
                beta + points,
            )
            best = min(best, value)
            beta = min(beta, value)
            if alpha >= beta:
                break
        return best

    def _ordered(self, table: _Table, cards: _Hand) -> list[int]:
        """Returns `cards`, the best immediate captures first."""
        return sorted(cards, key=lambda card: -self._capture(table, card)[1])

    def _capture(self, table: _Table, card: int) -> tuple[_Table, int]:
        """Returns the table after `card` is played, and the points it takes."""

        key = (table, card)
        if (result := self._captures.get(key)) is None:
            if taken := sweepstone.determine_capture(set(table), card):
                result = (table - taken, sum(self._values[c] for c in taken))
            else:
                result = (table | {card}, 0)
            self._captures[key] = result
        return result
