# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Tests the MatchRunner and the AgentHost, with each player in its own process.

The players are in `tests/players`.
"""

import logging
import os
import random
import re
import sys
import time
from pathlib import Path

import pytest

from sweepstone._game_manager import GameManager, GlobalStatus, card_value
from sweepstone._match_runner import (
    MatchRunner,
    _choose_cpus,
    check_submission,
    max_parallel_matches,
)
from sweepstone._options import Options, Timeouts
from sweepstone.player import Player, Status

PLAYERS = Path(__file__).parent / "players"
# Short limits, to keep the tests fast
TIMEOUTS = Timeouts(load=10, game_start=1, play=0.3)
OPTIONS = Options(timeouts=TIMEOUTS)


def make_status(hand0: set[int], hand1: set[int]) -> GlobalStatus:
    """Returns the status of a game about to start, with the given hands."""
    deck = {card: card_value(card) for card in range(1, max(hand0 | hand1) + 1)}
    return GlobalStatus(
        deck=deck,
        table=set(),
        hand=(set(hand0), set(hand1)),
        captured=(set(), set()),
        history=list(),
        discarded=set(deck) - hand0 - hand1,
    )


def is_running(pid: int) -> bool:
    """Whether a process exists."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_check_submission() -> None:
    assert check_submission(PLAYERS / "smallest.py", OPTIONS) == ("Smallest", "Test")


@pytest.mark.parametrize(
    ("file", "error"),
    [
        ("no_super.py", "not initialized"),
        ("no_id.py", "invalid POLITO_ID"),
        ("bad_name.py", "Invalid NAME"),
        ("missing.py", "No such file"),
    ],
)
def test_check_submission_rejects(file: str, error: str) -> None:
    with pytest.raises(RuntimeError, match=error):
        check_submission(PLAYERS / file, OPTIONS)


def test_move_and_stats() -> None:
    paths = (PLAYERS / "smallest.py", PLAYERS / "smallest.py")
    with MatchRunner(paths, OPTIONS) as runner:
        status = make_status({3, 5}, {4, 6})
        assert runner.names == ["Smallest", "Smallest"]
        assert runner.game_start(status, 0)
        assert runner.request_move(status, 0) == 3
        assert runner.request_move(status, 1) == 4
        [stats] = runner.stats[0]["play"]
        assert 0 <= stats.elapsed < TIMEOUTS.play
        assert stats.cpu_time >= 0


@pytest.mark.parametrize("level", [logging.WARNING, logging.INFO, logging.DEBUG])
def test_output_is_shown_only_with_vv(
    level: int, capfd: pytest.CaptureFixture[str]
) -> None:
    logging.getLogger("sweepstone").setLevel(level)
    assert check_submission(PLAYERS / "chatty.py", OPTIONS, label="chatty")
    paths = (PLAYERS / "chatty.py", PLAYERS / "smallest.py")
    with MatchRunner(paths, OPTIONS, labels=("Chatty", "Smallest")) as runner:
        assert runner.request_move(make_status({3, 5}, {4, 6}), 0) == 3
    shown = "".join(capfd.readouterr())
    lines = ("loaded", "stdout 3", "stderr 3", "file descriptor 3", "unfinished")
    if level > logging.DEBUG:
        # Dropped, and never saved
        assert "chatty:" not in shown
    else:
        assert "chatty's output:" in shown
        assert "Chatty's output:" in shown
        for line in lines:
            assert f"chatty: {line}" in shown
        # Written in a burst, the lines of a move are one entry of the log:
        # under the header, maybe after other lines, in the column of the
        # messages; the line of a header starts with its time or its level
        burst = r" *\n +".join(f"chatty: {line}" for line in lines[1:4])
        entry = rf"Chatty's output:[^\n]*\n(?: +chatty: [^\n]*\n)*? +{burst} *\n"
        assert re.search(entry, shown)


@pytest.mark.parametrize("debug", [False, True])
def test_status_hides_cards_unless_debug(debug: bool) -> None:
    paths = (PLAYERS / "smallest.py", PLAYERS / "smallest.py")
    with MatchRunner(paths, Options(timeouts=TIMEOUTS, debug=debug)) as runner:
        status = runner.make_status(make_status({1, 4}, {2, 3}), 0)
    assert status.hand == {1, 4}
    if debug:
        assert (status.opponent_hand, status.discarded) == ({2, 3}, set())
        assert status.opponent_captured == set()
    else:
        assert (
            status.opponent_hand is status.discarded is status.opponent_captured is None
        )


@pytest.mark.parametrize("debug", [False, True])
def test_debug_reaches_the_player(debug: bool) -> None:
    # The peeker raises an exception if it can't see the opponent's hand
    paths = (PLAYERS / "peeker.py", PLAYERS / "smallest.py")
    with MatchRunner(paths, Options(timeouts=TIMEOUTS, debug=debug)) as runner:
        move = runner.request_move(make_status({1, 2, 5}, {1, 3, 4}), 0)
    assert move == (2 if debug else None)


def test_idle_player_is_killed() -> None:
    paths = (PLAYERS / "idle.py", PLAYERS / "smallest.py")
    with MatchRunner(paths, OPTIONS) as runner:
        status = make_status({1, 2}, {3, 4})
        assert runner.game_start(status, 0)
        pid = runner.pids[0]
        assert is_running(pid)

        start = time.perf_counter()
        assert runner.request_move(status, 0) is None
        elapsed = time.perf_counter() - start
        # The MatchRunner waits for the time limit, plus a little, not forever
        assert TIMEOUTS.play <= elapsed < TIMEOUTS.play + 1
        assert runner.pids[0] is None
        assert not is_running(pid)

        # Until the next game, the side fails every call at once
        assert runner.request_move(status, 0) is None
        # The opponent is not affected
        assert runner.request_move(status, 1) == 3
        # The next game starts a new AgentHost
        assert runner.game_start(status, 0)
        assert runner.pids[0] not in (None, pid)


def test_idle_player_forfeits_each_game() -> None:
    paths = (PLAYERS / "idle.py", PLAYERS / "smallest.py")
    with MatchRunner(paths, OPTIONS) as runner:
        manager = GameManager(runner)
        deal = OPTIONS.make_deal(random.Random(0))
        pids = set()
        for first in (0, 1):
            status = manager.play_game(deal, first=first)
            assert status.forfeited == {0}
            assert status.score(0) == 0
            # The idle player moved once, at most: only the opponent's card is in
            assert len(status.history) == first
            pids.add(runner.pids[1])
        # The opponent kept the same process for the whole match
        assert len(pids) == 1


def test_exception_keeps_process_and_state() -> None:
    paths = (PLAYERS / "faulty.py", PLAYERS / "smallest.py")
    with MatchRunner(paths, OPTIONS) as runner:
        # With 1 in its hand, the first move raises an exception
        status = make_status({1, 5}, {3, 4})
        pid = runner.pids[0]
        assert runner.request_move(status, 0) is None
        assert runner.pids[0] == pid
        # The player remembers it has already moved once
        assert runner.request_move(status, 0) == 1


def test_crash_restarts_the_process() -> None:
    paths = (PLAYERS / "faulty.py", PLAYERS / "smallest.py")
    with MatchRunner(paths, OPTIONS) as runner:
        # With 2 in its hand, the first move crashes the process
        status = make_status({2, 5}, {3, 4})
        pid = runner.pids[0]
        assert runner.request_move(status, 0) is None
        assert runner.pids[0] is None
        assert not is_running(pid)
        # A new process, with a new player that has not moved yet
        assert runner.game_start(status, 0)
        assert runner.pids[0] not in (None, pid)
        assert runner.request_move(status, 0) is None


def test_late_reply_fails_but_keeps_process() -> None:
    paths = (PLAYERS / "faulty.py", PLAYERS / "smallest.py")
    with MatchRunner(paths, OPTIONS) as runner:
        # With 3 in its hand, the first move replies just after the limit
        status = make_status({3, 5}, {2, 4})
        pid = runner.pids[0]
        assert runner.request_move(status, 0) is None
        assert runner.stats[0]["play"][0].elapsed > TIMEOUTS.play
        assert runner.pids[0] == pid
        assert runner.request_move(status, 0) == 3


def test_side_that_cannot_start_fails_every_call() -> None:
    paths = (PLAYERS / "no_super.py", PLAYERS / "smallest.py")
    with MatchRunner(paths, OPTIONS) as runner:
        status = make_status({1, 2}, {3, 4})
        # The name of its directory
        assert runner.names[0] == "players"
        assert runner.pids[0] is None
        assert not runner.game_start(status, 0)
        assert runner.request_move(status, 0) is None
        assert runner.game_start(status, 1)


@pytest.mark.skipif(
    sys.platform != "linux", reason="the memory limit works only on Linux"
)
def test_memory_hog_gets_memory_error() -> None:
    paths = (PLAYERS / "hog.py", PLAYERS / "smallest.py")
    with MatchRunner(paths, Options(timeouts=TIMEOUTS, memory_limit=2)) as runner:
        # On its first move, the player tries to allocate 4 GiB
        status = make_status({1, 5}, {3, 4})
        pid = runner.pids[0]
        assert runner.request_move(status, 0) is None
        # The allocation failed with a `MemoryError`: the process is still there
        assert runner.pids[0] == pid
        assert runner.request_move(status, 0) == 1


@pytest.mark.skipif(
    sys.platform != "linux", reason="the CPU affinity works only on Linux"
)
@pytest.mark.parametrize("cpus", [1, 2])
def test_player_runs_on_its_cpus(cpus: int) -> None:
    if len(os.sched_getaffinity(0)) < 2 * cpus:
        pytest.skip(f"the test needs {2 * cpus} CPUs")
    # The pinned player plays the number of CPUs it may run on
    paths = (PLAYERS / "pinned.py", PLAYERS / "pinned.py")
    with MatchRunner(paths, Options(timeouts=TIMEOUTS, cpus=cpus)) as runner:
        status = make_status({1, 2}, {3, 4})
        assert runner.request_move(status, 0) == cpus
        assert runner.request_move(status, 1) == cpus


@pytest.mark.parametrize(
    ("available", "count", "expected"),
    [
        # The first CPU is left to the system, when there are enough
        (range(36), 1, ([1], [2])),
        (range(36), 2, ([1, 2], [3, 4])),
        (range(4), 2, ([0, 1], [2, 3])),
        # Too few CPUs: the sides share them
        (range(1), 1, ([0], [0])),
        (range(3), 2, ([0, 1], [2, 0])),
        ({3, 7, 9, 12}, 1, ([7], [9])),
    ],
)
def test_choose_cpus(
    monkeypatch: pytest.MonkeyPatch,
    available: range,
    count: int,
    expected: tuple[list[int], list[int]],
) -> None:
    monkeypatch.setattr(
        os, "sched_getaffinity", lambda pid: set(available), raising=False
    )
    assert (_choose_cpus(0, count), _choose_cpus(1, count)) == expected


@pytest.mark.parametrize(
    ("slot", "expected"),
    [(0, ([1], [2])), (1, ([3], [4])), (17, ([35], [1]))],
)
def test_parallel_matches_get_their_own_cpus(
    monkeypatch: pytest.MonkeyPatch, slot: int, expected: tuple[list[int], list[int]]
) -> None:
    monkeypatch.setattr(
        os, "sched_getaffinity", lambda pid: set(range(36)), raising=False
    )
    assert (_choose_cpus(0, 1, slot), _choose_cpus(1, 1, slot)) == expected


def test_max_parallel_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        os, "sched_getaffinity", lambda pid: set(range(36)), raising=False
    )
    # 35 CPUs left, 2 for each match
    assert max_parallel_matches(Options(cpus=1)) == 17
    assert max_parallel_matches(Options(cpus=4)) == 4
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: {0, 1}, raising=False)
    assert max_parallel_matches(Options(cpus=1)) == 1


def test_choose_cpus_without_limit() -> None:
    assert _choose_cpus(0, None) is None


def test_slow_loading_player_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "player.py"
    path.write_text(
        "import time\n" + (PLAYERS / "smallest.py").read_text() + "\ntime.sleep(60)\n",
        encoding="utf-8",
    )
    options = Options(timeouts=Timeouts(load=0.5, game_start=1, play=0.3))
    start = time.perf_counter()
    with pytest.raises(RuntimeError, match="no reply after 0.5 s"):
        check_submission(path, options)
    assert time.perf_counter() - start < 5


class _Valid(Player):
    NAME = "Valid Name v2 (beta)"

    def game_start(self, status: Status) -> None:
        pass

    def play(self, status: Status) -> int:
        return min(status.hand)


@pytest.mark.parametrize(
    "name", ["", " Lead", "Trail ", "Dot.", "Bad/Name", "x" * 65, 42, None]
)
def test_invalid_names_are_rejected(name: object) -> None:
    with pytest.raises(ValueError, match="Invalid NAME"):
        type("Bad", (_Valid,), {"NAME": name})()


def test_valid_name_is_accepted() -> None:
    assert _Valid()._initialized_by_framework
