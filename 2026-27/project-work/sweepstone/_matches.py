# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Matches, run many at a time, each on its own CPUs, and their results."""

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime
from itertools import product
from pathlib import Path
from queue import Queue
from typing import Self

from sweepstone._deals import load_deal
from sweepstone._game_manager import GameManager
from sweepstone._logger import sweepstone_logger as logger
from sweepstone._match_runner import MatchRunner
from sweepstone._options import Options, read_json, to_json

__all__ = [
    "GameResult",
    "MoveTimes",
    "Results",
    "Slots",
    "play_match",
    "play_matches",
    "read_results",
]


@dataclass(frozen=True)
class GameResult:
    """The result of a game, as the ranking needs it."""

    players: tuple[str, str]
    deal: str  # the name of the directory of the deal
    scores: tuple[int, int]
    forfeited: frozenset[str]


@dataclass
class MoveTimes:
    """The time of the moves of a player, in seconds."""

    count: int = 0
    total: float = 0.0
    max: float = 0.0

    def add(self, other: MoveTimes) -> None:
        self.count += other.count
        self.total += other.total
        self.max = max(self.max, other.max)


@dataclass
class Results:
    """The results of some matches, by the NAMEs of the players."""

    games: list[GameResult] = field(default_factory=list)
    move_times: dict[str, MoveTimes] = field(default_factory=dict)
    # When each match ended, by deal and pair
    played: dict[tuple[str, tuple[str, str]], datetime] = field(default_factory=dict)

    def add(self, data: dict) -> None:
        """Adds the results of a match, as `play_match` returns them."""
        pair = tuple(data["players"])
        self.played[data["deal"], pair] = datetime.fromisoformat(data["played"])
        for game in data["games"]:
            self.games.append(
                GameResult(
                    players=pair,
                    deal=data["deal"],
                    scores=(game["scores"][pair[0]], game["scores"][pair[1]]),
                    forfeited=frozenset(game["forfeited"]),
                )
            )
        for player, times in data["move_times"].items():
            self.move_times.setdefault(player, MoveTimes()).add(MoveTimes(**times))


class Slots:
    """A pool of threads, each running a match on its own CPUs (its slot)."""

    def __init__(self, jobs: int) -> None:
        self._executor = ThreadPoolExecutor(max_workers=jobs)
        self._free = Queue()
        for slot in range(jobs):
            self._free.put(slot)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._executor.shutdown(cancel_futures=True)

    def map(self, function: Callable, items: Iterable) -> list:
        """Calls `function(slot, item)` for each item; returns the results."""

        def run(item: object) -> object:
            slot = self._free.get()
            try:
                return function(slot, item)
            finally:
                self._free.put(slot)

        return list(self._executor.map(run, items))


def play_match(
    pair: tuple[str, str],
    paths: tuple[Path, Path],
    options: Options,
    deal: str,
    slot: int = 0,
) -> dict:
    """Plays the deal of `options` for its rounds, in the same processes.

    `pair` holds the NAMEs of the players of `paths`, as the competition
    knows them. In each round, each player moves first once. Returns the
    results as a JSON object; `deal` names the deal in it. What the players
    write, such as `print` and `ic`, goes on the screen only with -vv, each
    line after the NAME of its player.
    """

    if options.deal is None:
        raise ValueError(f"No deal in the options of deal {deal}")
    games = list()
    with MatchRunner(paths, options, slot, labels=pair) as runner:
        manager = GameManager(runner)
        for round_number, first in product(range(options.rounds), (0, 1)):
            status = manager.play_game(options.deal, first)
            games.append(
                {
                    "round": round_number,
                    "first": pair[first],
                    "scores": {pair[side]: status.score(side) for side in (0, 1)},
                    "forfeited": sorted(pair[side] for side in status.forfeited),
                    "history": status.history,
                }
            )
        move_times = dict()
        for side, player in enumerate(pair):
            times = [stats.elapsed for stats in runner.stats[side]["play"]]
            move_times[player] = vars(
                MoveTimes(len(times), sum(times), max(times, default=0))
            )
    return {
        "deal": deal,
        "players": list(pair),
        # When the match ended, in local time, with its offset from UTC
        "played": datetime.now().astimezone().isoformat(timespec="seconds"),
        "games": games,
        "move_times": move_times,
    }


def play_matches(
    pairs: Iterable[tuple[str, str]],
    deal_dirs: Iterable[Path],
    paths: dict[str, Path],
    options: Options,
    jobs: int,
    rounds: int | None = None,
    save: bool = True,
) -> list[dict]:
    """Plays each pair of players on each deal; returns the results.

    The players are known by their NAMEs, and `paths` gives the `player.py`
    of each. The options of the games are `options`, with those of each
    deal (see `load_deal`). Runs `jobs` matches in parallel, each on its own
    CPUs. With
    `save`, the results of a match go in the directory of its deal, in
    `A - B.json`, A and B being the NAMEs of the players, and the matches
    already there are skipped. `rounds`, if given, replaces the rounds in the
    options of the deals.
    """

    pairs = [tuple(sorted(pair)) for pair in pairs]
    matches = list()
    for deal_dir in deal_dirs:
        deal_options = load_deal(deal_dir, options)
        if rounds is not None:
            deal_options = replace(deal_options, rounds=rounds)
        for pair in pairs:
            path = deal_dir / f"{pair[0]} - {pair[1]}.json"
            if not (save and path.exists()):
                matches.append((pair, deal_options, deal_dir.name, path))
    logger.info("%d matches to play, %d at a time", len(matches), jobs)

    def play_one(slot: int, match: tuple) -> dict:
        pair, options, deal, path = match
        result = play_match(pair, (paths[pair[0]], paths[pair[1]]), options, deal, slot)
        if save:
            # Write and rename, so that an interruption leaves no partial file
            partial = path.with_suffix(".partial")
            partial.write_text(to_json(result), encoding="utf-8")
            partial.rename(path)
        logger.info("Deal %s: %s vs. %s, done", deal, *pair)
        return result

    with Slots(jobs) as slots:
        return slots.map(play_one, matches)


def read_results(deals_dir: Path) -> Results:
    """Reads the results of all the matches on all the deals."""

    results = Results()
    for path in sorted(deals_dir.glob("*/* - *.json")):
        data = read_json(path)
        try:
            results.add(data)
        except (AttributeError, KeyError, TypeError, ValueError) as problem:
            # JSON, but not the results of a match
            raise ValueError(
                f"Invalid results in {path} ({problem}): delete the file, and "
                "run play again to play the match"
            ) from problem
    return results
