# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Matches, run many at a time, each on its own CPUs, and their results."""

import threading
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime
from itertools import combinations, product
from pathlib import Path
from queue import Queue
from typing import Self

from sweepstone._deals import find_deals, load_deal
from sweepstone._game_manager import GameManager
from sweepstone._logger import sweepstone_logger as logger
from sweepstone._match_runner import MatchRunner
from sweepstone._options import Options, read_json, to_json

__all__ = [
    "RESULTS_FILE",
    "GameResult",
    "MoveTimes",
    "Results",
    "Slots",
    "complete_rounds",
    "play_match",
    "play_matches",
    "read_matches_of",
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

    def add(self, data: dict, rounds: int | None = None) -> None:
        """Adds the results of a match, as `play_match` returns them.

        With `rounds`, only the games of its first rounds count, and only if
        the match has them all; if not, it is as if not played yet.
        """

        pair = tuple(data["players"])
        played = datetime.fromisoformat(data["played"])
        games = data["games"]
        if rounds is not None:
            if complete_rounds(games) < rounds:
                return
            games = [game for game in games if game["round"] < rounds]
        self.played[data["deal"], pair] = played
        for game in games:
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


def complete_rounds(games: Iterable[dict]) -> int:
    """Returns how many rounds of a match are complete, from the first one.

    A round is complete with its two games, one each player moves first.
    """

    count = Counter(game["round"] for game in games)
    complete = 0
    while count[complete] == 2:
        complete += 1
    return complete


def deal_number(deal: str) -> str:
    """Returns the name of a deal for the messages: 7 for 007."""
    return str(int(deal)) if deal.isdigit() else deal


def game_number(round_number: int, first: int) -> int:
    """Returns the number of a game in its match, from 1.

    In each round, the game in which side 0 moves first comes first: 1 and
    2 in the first round, 3 and 4 in the second, and so on.
    """
    return 2 * round_number + first + 1


def _log_result(
    deal: str,
    pair: tuple[str, str],
    scores: tuple[int, int],
    round_number: int,
    first: int,
) -> None:
    """Logs the result of a game, played or saved, such as `Deal 7.1: A 0 - 2 B`.

    `pair` and `scores` are by side; `first`, the side that moved first,
    is on the left. The deal is followed by the number of the game in the
    match (see `game_number`).
    """
    second = 1 - first
    logger.info(
        "Deal %s.%d: %s %d - %d %s",
        deal_number(deal),
        game_number(round_number, first),
        pair[first],
        scores[first],
        scores[second],
        pair[second],
    )


def _log_saved(match: _Match, rounds: int) -> None:
    """Logs the results of the games of the first `rounds` saved of `match`."""
    for game in match.saved["games"]:
        if game["round"] < rounds:
            scores = tuple(game["scores"])
            _log_result(
                match.results.deal, match.sides, scores, game["round"], game["first"]
            )


def play_match(
    pair: tuple[str, str],
    paths: tuple[Path, Path],
    options: Options,
    deal: str,
    slot: int = 0,
    first_round: int = 0,
) -> dict:
    """Plays the deal of `options` for its rounds, in the same processes.

    `pair` holds the NAMEs of the players of `paths`, as the competition
    knows them. In each round, each player moves first once; the rounds
    before `first_round` are not played. Returns the results as a JSON
    object; `deal` names the deal in it. What the players write, such as
    `print` and `ic`, goes on the screen only with -vv, under the NAME of its
    player.
    """

    if options.deal is None:
        raise ValueError(f"No deal in the options of deal {deal}")
    games = list()
    with MatchRunner(paths, options, slot, labels=pair) as runner:
        manager = GameManager(runner)
        rounds = range(first_round, options.rounds)
        for round_number, first in product(rounds, (0, 1)):
            status = manager.play_game(options.deal, first)
            scores = (status.score(0), status.score(1))
            _log_result(deal, pair, scores, round_number, first)
            games.append(
                {
                    "round": round_number,
                    "first": pair[first],
                    "scores": {pair[side]: status.score(side) for side in (0, 1)},
                    "forfeited": sorted(pair[side] for side in status.forfeited),
                    "reasons": {pair[s]: why for s, why in status.reasons.items()},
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


RESULTS_FILE = "results.json"


class _DealResults:
    """The matches played on a deal, as its `results.json` holds them.

    A match is known only by the signatures of the code of its players,
    whatever their NAMEs: its record holds the two `signatures`, in order,
    and its games and the times of the moves by side, 0 and 1, the side of
    each signature. The NAMEs are those of `submissions.json`, given when the
    match is read or played.
    """

    def __init__(self, deal_dir: Path) -> None:
        self.deal = deal_dir.name
        self.path = deal_dir / RESULTS_FILE
        self._lock = threading.Lock()
        self._records = dict()
        if not self.path.exists():
            return
        data = read_json(self.path)
        try:
            for record in data["matches"]:
                self._records[tuple(record["signatures"])] = record
                # Only to check it
                Results().add(_to_view(record, self.deal, ("A", "B")))
        except (AttributeError, KeyError, TypeError, ValueError) as problem:
            # JSON, but not the results of the matches
            raise ValueError(
                f"Invalid results in {self.path} ({problem}): delete the file, "
                "to play the matches of the deal again"
            ) from problem

    def get(self, signatures: tuple[str, str]) -> dict | None:
        """Returns the record of the match between `signatures`, if any."""
        return self._records.get(tuple(sorted(signatures)))

    def put(self, record: dict) -> None:
        """Saves the record of a match, replacing the one before, if any."""
        with self._lock:
            self._records[tuple(record["signatures"])] = record
            data = {"matches": [self._records[k] for k in sorted(self._records)]}
            # Write and rename, so that an interruption leaves no partial file
            partial = self.path.with_suffix(".partial")
            partial.write_text(to_json(data), encoding="utf-8")
            partial.rename(self.path)


def _sides(pair: tuple[str, str], signatures: dict[str, str]) -> tuple[str, str]:
    """Returns the NAMEs of `pair` in the order of their signatures: by side."""
    first, second = pair
    if signatures[first] > signatures[second]:
        return second, first
    return first, second


def _to_record(view: dict, sides: tuple[str, str], signatures: dict[str, str]) -> dict:
    """Returns the record of a match, by side, from its view, by NAME."""

    side_of = {name: side for side, name in enumerate(sides)}
    return {
        "signatures": [signatures[name] for name in sides],
        "played": view["played"],
        "games": [
            {
                "round": game["round"],
                "first": side_of[game["first"]],
                "scores": [game["scores"][name] for name in sides],
                "forfeited": sorted(side_of[name] for name in game["forfeited"]),
                # Why each side forfeited, `None` if it didn't
                "reasons": [game.get("reasons", {}).get(name) for name in sides],
                "history": game["history"],
            }
            for game in view["games"]
        ],
        "move_times": [view["move_times"][name] for name in sides],
    }


def _to_view(record: dict, deal: str, sides: tuple[str, str]) -> dict:
    """Returns the view of a match, by NAME, as `play_match` returns it.

    `sides` holds the NAMEs of the players of the record, by side.
    """

    return {
        "deal": deal,
        "players": sorted(sides),
        "played": record["played"],
        "games": [
            {
                "round": game["round"],
                "first": sides[game["first"]],
                "scores": dict(zip(sides, game["scores"], strict=True)),
                "forfeited": sorted(sides[side] for side in game["forfeited"]),
                "reasons": {
                    sides[side]: reason
                    for side, reason in enumerate(game.get("reasons", (None, None)))
                    if reason is not None
                },
                "history": game["history"],
            }
            for game in record["games"]
        ],
        "move_times": dict(zip(sides, record["move_times"], strict=True)),
    }


def _join(saved: dict, played: dict, first_round: int) -> dict:
    """Returns the record of a match, with the rounds just played added."""

    games = [game for game in saved["games"] if game["round"] < first_round]
    move_times = list()
    for before, after in zip(saved["move_times"], played["move_times"], strict=True):
        times = MoveTimes(**before)
        times.add(MoveTimes(**after))
        move_times.append(vars(times))
    return played | {"games": games + played["games"], "move_times": move_times}


@dataclass(frozen=True)
class _Match:
    """A match to play on a deal, and what is already played of it, if any."""

    sides: tuple[str, str]  # the NAMEs of the players, by side
    options: Options
    results: _DealResults
    saved: dict | None


def play_matches(
    pairs: Iterable[tuple[str, str]],
    deal_dirs: Iterable[Path],
    paths: dict[str, Path],
    options: Options,
    jobs: int,
    signatures: dict[str, str],
    rounds: int | None = None,
    again: bool = False,
) -> list[dict]:
    """Plays each pair of players on each deal; returns the results.

    The players are known by their NAMEs, as `submissions.json` gives them:
    `paths` gives the `player.py` of each, and `signatures` the signature
    of its code (see `signature`), which is all that tells a player from
    another. The options of the games are `options`, with those of each
    deal (see `load_deal`); `rounds`, if given, replaces the rounds of the
    deals. Runs `jobs` matches in parallel, each on its own CPUs.

    The matches of a deal are saved in its `results.json`, each known only
    by the signatures of its players, whatever their NAMEs. A match is
    played only once: if it is already saved, only the rounds it lacks are
    played, if any, and added to it; with `again`, it is played from the
    first round, and replaces the one saved. A player whose code changed has
    another signature, so its matches are new.

    Returns the results of all the matches, those already saved included,
    with only the games of their first `rounds`, by the NAMEs of the players.

    Raises
    ------
    ValueError
        If a player would play against itself: the same NAME, or the same
        code, on both sides.
    """

    pairs = [tuple(sorted(pair)) for pair in pairs]
    for first, second in pairs:
        # Never against itself, even under another NAME
        if first == second or signatures[first] == signatures[second]:
            raise ValueError(
                f"{first} and {second} are the same player: a player never "
                "plays against itself"
            )
    matches = list()
    for deal_dir in deal_dirs:
        deal_options = load_deal(deal_dir, options)
        if rounds is not None:
            deal_options = replace(deal_options, rounds=rounds)
        results = _DealResults(deal_dir)
        for pair in pairs:
            saved = results.get((signatures[pair[0]], signatures[pair[1]]))
            if again:
                # Played from the first round, as if never played
                saved = None
            matches.append(
                _Match(_sides(pair, signatures), deal_options, results, saved)
            )
    to_play = [m for m in matches if _rounds_saved(m) < m.options.rounds]
    logger.info(
        "%d matches: %d already played, %d to play, %d at a time",
        len(matches),
        len(matches) - len(to_play),
        len(to_play),
        jobs,
    )
    # The results of the matches already played are shown all the same
    for match in matches:
        if _rounds_saved(match) < match.options.rounds:
            continue
        played_on = datetime.fromisoformat(match.saved["played"])
        logger.debug(
            "Not starting deal %s: %s vs. %s (played on %s)",
            deal_number(match.results.deal),
            *sorted(match.sides),
            f"{played_on:%Y-%m-%d %H:%M}",
        )
        _log_saved(match, match.options.rounds)

    def play_one(slot: int, match: _Match) -> dict:
        sides, deal = match.sides, match.results.deal
        first_round = _rounds_saved(match)
        # When the match starts, with the results of the rounds already saved
        logger.debug("Starting deal %s: %s vs. %s", deal_number(deal), *sorted(sides))
        if first_round:
            _log_saved(match, first_round)
        view = play_match(
            sides,
            (paths[sides[0]], paths[sides[1]]),
            match.options,
            deal,
            slot,
            first_round,
        )
        record = _to_record(view, sides, signatures)
        if match.saved is not None:
            record = _join(match.saved, record, first_round)
        match.results.put(record)
        return record

    with Slots(jobs) as slots:
        played = dict(zip(map(id, to_play), slots.map(play_one, to_play)))
    views = list()
    for match in matches:
        record = played.get(id(match), match.saved)
        view = _to_view(record, match.results.deal, match.sides)
        games = [g for g in view["games"] if g["round"] < match.options.rounds]
        views.append(view | {"games": games})
    return views


def _rounds_saved(match: _Match) -> int:
    """Returns how many rounds of a match are already played, and saved."""
    return 0 if match.saved is None else complete_rounds(match.saved["games"])


def read_results(
    deals_dir: Path, options: Options, signatures: dict[str, str]
) -> Results:
    """Reads the results of the matches between some players, on all the deals.

    The players are known by their NAMEs; `signatures` gives the signature of
    the code of each, which is all that finds their matches. Only the games of
    the rounds of each deal count, as `options` and its `deal.json` give
    them, and only the matches that have them all.
    """

    results = Results()
    for deal_dir in find_deals(deals_dir):
        rounds = load_deal(deal_dir, options).rounds
        saved = _DealResults(deal_dir)
        for pair in combinations(sorted(signatures), 2):
            record = saved.get((signatures[pair[0]], signatures[pair[1]]))
            if record is not None:
                view = _to_view(record, saved.deal, _sides(pair, signatures))
                results.add(view, rounds)
    return results


def read_matches_of(
    deals_dir: Path, player: str, signatures: dict[str, str]
) -> list[dict]:
    """Returns the matches of `player` saved on all the deals, in order.

    The players are known by their NAMEs; `signatures` gives the signature
    of the code of each, which is all that finds their matches. Each match
    is a view, as `play_match` returns it, with all the games saved, those
    beyond the rounds of the deal too, against each other player, by NAME.
    """

    matches = list()
    for deal_dir in find_deals(deals_dir):
        saved = _DealResults(deal_dir)
        for other in sorted(signatures.keys() - {player}):
            pair = (player, other)
            record = saved.get((signatures[player], signatures[other]))
            if record is not None:
                matches.append(_to_view(record, saved.deal, _sides(pair, signatures)))
    return matches
