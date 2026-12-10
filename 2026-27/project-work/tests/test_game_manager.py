# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Tests the GameManager, with a scripted stand-in for the MatchRunner."""

import random
from collections.abc import Callable

import numpy as np

from sweepstone._game_manager import GameManager, GlobalStatus
from sweepstone._options import Deal, Options

type Strategy = Callable[[GlobalStatus, int], object]


def smallest(status: GlobalStatus, side: int) -> int:
    return min(status.hand[side])


def illegal_after(num_moves: int) -> Strategy:
    """Plays the smallest card `num_moves` times, then a card not in hand."""

    moves = 0

    def strategy(status: GlobalStatus, side: int) -> int:
        nonlocal moves
        moves += 1
        return min(status.hand[side]) if moves <= num_moves else 999

    return strategy


class ScriptedRunner:
    """Plays each side with a function, in this process, and logs the calls."""

    def __init__(self, strategies: tuple[Strategy, Strategy], *, failing_starts=()):
        self.names = ["Side 0", "Side 1"]
        self.problems: list[str | None] = [None, None]
        self.strategies = strategies
        self.failing_starts = set(failing_starts)
        self.calls: list[tuple[str, int]] = []
        self.hands_at_start: list[set[int]] = [set(), set()]

    def game_start(self, global_status: GlobalStatus, side: int) -> bool:
        self.calls.append(("game_start", side))
        self.hands_at_start[side] = set(global_status.hand[side])
        is_failing = side in self.failing_starts
        self.problems[side] = "game_start(): failed" if is_failing else None
        return not is_failing

    def request_move(self, global_status: GlobalStatus, side: int) -> object:
        self.calls.append(("play", side))
        move = self.strategies[side](global_status, side)
        # As the MatchRunner, which returns `None` when the call failed
        self.problems[side] = "play(): failed" if move is None else None
        return move


# A deck of 8 cards: the first player gets 1, 2, 6; the second 3, 4, 5
SMALL_DEAL = Deal(
    player1=frozenset({1, 2, 6}),
    player2=frozenset({3, 4, 5}),
    unused=frozenset({7, 8}),
)
# A random deal of 100 cards, 10 of them discarded
FULL_DEAL = Options().make_deal(random.Random(42))


def test_random_game_plays_every_card() -> None:
    runner = ScriptedRunner((smallest, smallest))
    status = GameManager(runner).play_game(FULL_DEAL, first=0)
    assert status.is_over
    assert not status.forfeited
    assert len(status.history) == 90
    # Each card played is either captured by one player or left on the table
    assert status.captured[0] | status.captured[1] | status.table == set(status.history)
    assert not status.captured[0] & status.captured[1]
    assert len(status.discarded) == 10
    assert not status.discarded & set(status.history)


def test_deal_gives_player1_to_the_first_to_move() -> None:
    for first in (0, 1):
        runner = ScriptedRunner((smallest, smallest))
        status = GameManager(runner).play_game(SMALL_DEAL, first=first)
        assert runner.hands_at_start[first] == {1, 2, 6}
        assert runner.hands_at_start[1 - first] == {3, 4, 5}
        assert status.discarded == {7, 8}


def test_moves_alternate_from_the_first() -> None:
    runner = ScriptedRunner((smallest, smallest))
    GameManager(runner).play_game(SMALL_DEAL, first=1)
    assert [side for method, side in runner.calls if method == "play"] == [1, 0] * 3


def test_known_game() -> None:
    # 1, 3 and 2 stay on the table; 4 captures {1, 3}; 6 and 5 stay on the table
    runner = ScriptedRunner((smallest, smallest))
    status = GameManager(runner).play_game(SMALL_DEAL, first=0)
    assert status.history == [1, 3, 2, 4, 6, 5]
    assert status.captured == (set(), {1, 3, 4})
    assert status.table == {2, 5, 6}
    assert (status.score(0), status.score(1)) == (0, 1 - 3 + 8)


def test_illegal_move_forfeits() -> None:
    runner = ScriptedRunner((smallest, lambda status, side: 999))
    status = GameManager(runner).play_game(FULL_DEAL, first=0)
    assert status.forfeited == {1}
    assert status.reasons == {1: "play(): 999 is not a card in hand"}
    assert len(status.history) == 1
    assert (status.score(0), status.score(1)) == (0, 0)


def test_opponent_keeps_its_captures() -> None:
    # As in the known game, until 4 captures {1, 3}; then side 0 forfeits
    runner = ScriptedRunner((illegal_after(2), smallest))
    status = GameManager(runner).play_game(SMALL_DEAL, first=0)
    assert status.forfeited == {0}
    assert status.history == [1, 3, 2, 4]
    assert (status.score(0), status.score(1)) == (0, 1 - 3 + 8)


def test_forfeiting_player_scores_0() -> None:
    # As in the known game, until 4 captures {1, 3}; then side 1 forfeits
    runner = ScriptedRunner((smallest, illegal_after(2)))
    status = GameManager(runner).play_game(SMALL_DEAL, first=0)
    assert status.forfeited == {1}
    assert status.history == [1, 3, 2, 4, 6]
    # The captured cards stay in the status, but they don't count
    assert status.captured == (set(), {1, 3, 4})
    assert (status.score(0), status.score(1)) == (0, 0)


def test_true_is_not_card_1() -> None:
    # `True == 1` in Python, but it is not a card
    runner = ScriptedRunner((lambda status, side: True, smallest))
    status = GameManager(runner).play_game(SMALL_DEAL, first=0)
    assert status.forfeited == {0}


def test_failed_move_forfeits() -> None:
    # The MatchRunner returns `None` when the call failed
    runner = ScriptedRunner((smallest, lambda status, side: None))
    status = GameManager(runner).play_game(SMALL_DEAL, first=0)
    assert status.forfeited == {1}
    # Why, as the MatchRunner tells it
    assert status.reasons == {1: "play(): failed"}


def test_integral_moves_are_accepted() -> None:
    runner = ScriptedRunner(
        (lambda status, side: np.int64(smallest(status, side)), smallest)
    )
    status = GameManager(runner).play_game(SMALL_DEAL, first=0)
    assert not status.forfeited
    assert all(type(card) is int for card in status.history)


def test_failed_game_start_forfeits() -> None:
    runner = ScriptedRunner((smallest, smallest), failing_starts={0})
    status = GameManager(runner).play_game(SMALL_DEAL, first=1)
    assert status.forfeited == {0}
    assert status.captured == (set(), set())
    assert ("play", 0) not in runner.calls and ("play", 1) not in runner.calls


def test_both_fail_game_start() -> None:
    runner = ScriptedRunner((smallest, smallest), failing_starts={0, 1})
    status = GameManager(runner).play_game(SMALL_DEAL, first=0)
    assert status.forfeited == {0, 1}
    assert status.reasons == {0: "game_start(): failed", 1: "game_start(): failed"}
    assert (status.score(0), status.score(1)) == (0, 0)
