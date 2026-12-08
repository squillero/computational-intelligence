# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Runs the Sweepstone competition in four steps, as docs/tournament.md says.

\b
  prepare-deal  adds deals to the pool (deals/000/sweepstone.json,
                deals/001/...); run it several times, with different
                options, to make the pool
  qualify       plays each submission against Greedor on the first 5 deals, and
                writes the list of the competitors in deals/competitors.json; if
                there are no deals yet, it prepares those 5 first
  play          plays, on each deal, all the matches between the competitors,
                and writes the results of each one in deals/D/A - B.json, A
                and B being the NAMEs of the players
  rank          reads the results, and prints the ranking

`qualify` plays all the submissions again at each run, keeping the previous
qualification renamed with the date and time; `play` skips the matches whose
results already exist: run it again to go on after an interruption.
"""

import json
import logging
import random
import sys
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field, fields, replace
from datetime import datetime
from itertools import combinations, product
from pathlib import Path
from queue import Queue
from typing import Annotated, Self

import typer
from rich.console import Console
from rich.table import Table

from sweepstone._game_manager import GameManager
from sweepstone._logger import sweepstone_logger as logger
from sweepstone._match_runner import (
    MatchRunner,
    check_submission,
    max_parallel_matches,
)
from sweepstone._options import Deal, Options, Timeouts, to_json

DEFAULT_OPTIONS = Path("sweepstone.json")
DEFAULT_DEALS = Path("deals")
DEFAULT_SUBMISSIONS = Path("submissions")
DEFAULT_QUALIFIER = "squillero"
PLAYER_FILE = "player.py"
QUALIFYING_DEALS = 5
DEFAULT_NUM_DEALS = QUALIFYING_DEALS
COMPETITORS_FILE = "competitors.json"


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
class Ranking:
    """The outcome of the competition, as docs/tournament.md describes it.

    `points` and `games` hold the players left in the competition, with the
    points and the number of the games that count.
    """

    points: dict[str, int]
    games: dict[str, int]
    forfeits: dict[str, set[str]]  # the deals each player forfeited on
    removed: set[str]  # the players that forfeited on two deals or more
    void_deals: set[str]  # the deals removed from the pool


@dataclass
class Qualification:
    """The outcome of the qualification, as written in `competitors.json`.

    A player is known by its `NAME`: the submissions whose player has the
    same `NAME`, those of a team, are one player.
    """

    qualifier: str  # the NAME of the player to beat
    deals: list[str]
    # The NAME of the player of each submission that can be loaded
    players: dict[str, str]
    # The players that take part in the competition, and their player.py
    competitors: dict[str, str]
    # Why each other submission doesn't
    excluded: dict[str, str]
    # The total score of each player that played, and the qualifier's
    scores: dict[str, tuple[int, int]]

    @classmethod
    def load(cls, deals_dir: Path) -> Qualification:
        """Reads `competitors.json` from the directory of the deals."""
        path = deals_dir / COMPETITORS_FILE
        if not path.exists():
            raise FileNotFoundError(f"No {path}: run qualify first")
        return cls(**json.loads(path.read_text(encoding="utf-8")))

    def save(self, deals_dir: Path) -> None:
        """Writes `competitors.json` in the directory of the deals."""
        path = deals_dir / COMPETITORS_FILE
        path.write_text(to_json(vars(self)), encoding="utf-8")

    def submissions_of(self, player: str) -> list[str]:
        """Returns the submissions of a player, more than one for a team."""
        return [s for s, name in self.players.items() if name == player]


@dataclass
class Results:
    """The results of some matches, by the NAMEs of the players."""

    games: list[GameResult] = field(default_factory=list)
    move_times: dict[str, MoveTimes] = field(default_factory=dict)

    def add(self, data: dict) -> None:
        """Adds the results of a match, as `play_match` returns them."""
        pair = tuple(data["players"])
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


@dataclass(frozen=True)
class Submission:
    """A submission that can be loaded: its `player.py`, and its `NAME`."""

    path: Path
    name: str


# prepare-deal


def prepare_deal(options: Options, num_deals: int, deals_dir: Path) -> list[Path]:
    """Adds `num_deals` deals to the pool, each in a directory of `deals_dir`.

    The deals are numbered 000, 001, ..., after those already in the pool, and
    each directory holds the options and the deal. `deals_dir` is created if
    needed. With a seed, each deal is drawn from the seed and its number, so
    that the same calls of `prepare_deal` make the same pool.
    """

    deals_dir.mkdir(parents=True, exist_ok=True)
    first = 1 + max((int(d.name) for d in _numbered(deals_dir)), default=-1)
    directories = [deals_dir / f"{n:03d}" for n in range(first, first + num_deals)]
    for number, directory in enumerate(directories, start=first):
        rng = random.Random(
            None if options.seed is None else f"{options.seed}:{number}"
        )
        directory.mkdir()
        replace(options, deal=options.make_deal(rng)).save(
            directory / "sweepstone.json"
        )
    logger.info(
        "Added %d deals to %s: %s to %s",
        num_deals,
        deals_dir,
        directories[0].name,
        directories[-1].name,
    )
    return directories


def _numbered(deals_dir: Path) -> list[Path]:
    """Returns the directories of `deals_dir` named by a number, in order."""
    directories = [d for d in deals_dir.iterdir() if d.is_dir() and d.name.isdigit()]
    return sorted(directories, key=lambda d: int(d.name))


# Submissions and matches, for qualify and play


def find_submissions(
    directory: Path,
    options: Options,
    jobs: int = 1,
    problems: dict[str, str] | None = None,
) -> dict[str, Submission]:
    """Returns each submission that can be loaded, by id.

    The id of a submission is the name of its directory; the other files in
    the directory are for the player's own use. The submissions that can't
    be loaded are left out, and why goes in `problems`, if given.
    """

    paths = sorted(directory.glob(f"*/{PLAYER_FILE}"))
    with _Slots(jobs) as slots:
        loaded = slots.map(lambda slot, path: _load(path, options, slot), paths)
    submissions = dict()
    for path, (name, problem) in zip(paths, loaded):
        if problem is None:
            submissions[path.parent.name] = Submission(path, name)
        else:
            logger.error("Can't load %s (%s)", path, problem)
            if problems is not None:
                problems[path.parent.name] = problem
    return submissions


def _load(path: Path, options: Options, slot: int) -> tuple[str | None, str | None]:
    """Returns the NAME of a submission, or why it can't be loaded."""
    try:
        name, _ = check_submission(path, options, slot)
    except RuntimeError as problem:
        return None, str(problem)
    return name, None


def group_by_name(
    submissions: dict[str, Submission], qualifier: str, excluded: dict[str, str]
) -> dict[str, list[str]]:
    """Groups the submissions by the NAME of their player: a team is one player.

    A submission whose player has the NAME of the qualifier goes in
    `excluded`. The submissions of a team should be the same: a warning says
    if their `player.py` differ, and the first one plays for all.
    """

    players: dict[str, list[str]] = dict()
    for submission, found in sorted(submissions.items()):
        if found.name == qualifier:
            excluded[submission] = (
                f"its NAME is the one of the player to beat, {qualifier!r}: change NAME"
            )
        else:
            players.setdefault(found.name, []).append(submission)
    for name, team in players.items():
        if len({submissions[s].path.read_bytes() for s in team}) > 1:
            logger.warning(
                "%s: the submissions %s have different player.py files; "
                "%s plays for all",
                name,
                ", ".join(team),
                team[0],
            )
    return players


class _Slots:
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

    `pair` holds the NAMEs of the players of `paths`. In each round, each
    player moves first once. Returns the results as a JSON object; `deal`
    names the deal in it.

    Raises
    ------
    ValueError
        If the NAME of a player is no longer the one in `pair`.
    """

    if options.deal is None:
        raise ValueError(f"No deal in the options of deal {deal}")
    games = list()
    with MatchRunner(paths, options, slot) as runner:
        for side in (0, 1):
            # Without a NAME, the player was not loaded, and forfeits
            if runner.names[side] not in (pair[side], paths[side].parent.name):
                raise ValueError(
                    f"The NAME of {paths[side]} is now {runner.names[side]!r}, "
                    f"not {pair[side]!r}: run qualify again"
                )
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
        "games": games,
        "move_times": move_times,
    }


def has_deals(deals_dir: Path) -> bool:
    """Tells whether `deals_dir` holds any deal."""
    return deals_dir.is_dir() and any(
        (d / "sweepstone.json").exists() for d in _numbered(deals_dir)
    )


def find_deals(deals_dir: Path) -> list[Path]:
    """Returns the directories of the deals, in order."""
    if not deals_dir.is_dir():
        raise FileNotFoundError(f"No {deals_dir}: run prepare-deal first")
    deal_dirs = [d for d in _numbered(deals_dir) if (d / "sweepstone.json").exists()]
    if not deal_dirs:
        raise FileNotFoundError(f"No deals in {deals_dir}: run prepare-deal first")
    return deal_dirs


def play_matches(
    pairs: Iterable[tuple[str, str]],
    deal_dirs: Iterable[Path],
    paths: dict[str, Path],
    jobs: int,
    rounds: int | None = None,
    save: bool = True,
) -> list[dict]:
    """Plays each pair of players on each deal; returns the results.

    The players are known by their NAMEs, and `paths` gives the `player.py`
    of each. Runs `jobs` matches in parallel, each on its own CPUs. With
    `save`, the results of a match go in the directory of its deal, in
    `A - B.json`, A and B being the NAMEs of the players, and the matches
    already there are skipped. `rounds`, if given, replaces the rounds in the
    options of the deals.
    """

    pairs = [tuple(sorted(pair)) for pair in pairs]
    matches = list()
    for deal_dir in deal_dirs:
        options = Options.load(deal_dir / "sweepstone.json")
        if rounds is not None:
            options = replace(options, rounds=rounds)
        for pair in pairs:
            path = deal_dir / f"{pair[0]} - {pair[1]}.json"
            if not (save and path.exists()):
                matches.append((pair, options, deal_dir.name, path))
    logger.info("%d matches to play, %d at a time", len(matches), jobs)

    def play_one(slot: int, match: tuple) -> dict:
        pair, options, deal, path = match
        result = play_match(pair, (paths[pair[0]], paths[pair[1]]), options, deal, slot)
        if save:
            # Write and rename, so that an interruption leaves no partial file
            partial = path.with_suffix(".partial")
            partial.write_text(to_json(result), encoding="utf-8")
            partial.rename(path)
        logger.info("Deal %s: %s vs %s, done", deal, *pair)
        return result

    with _Slots(jobs) as slots:
        return slots.map(play_one, matches)


# qualify


def qualify(
    submissions_dir: Path,
    deals_dir: Path,
    qualifier_path: Path = DEFAULT_SUBMISSIONS / DEFAULT_QUALIFIER / PLAYER_FILE,
    jobs: int | None = None,
    everyone: bool = False,
) -> Qualification:
    """Plays each player against the qualifier on the first deals.

    If there are no deals yet, it prepares the qualifying ones first, with
    the options in `sweepstone.json`, as `prepare-deal` would.

    The players are known by their NAMEs: the submissions with the same
    NAME, those of a team, are one player. A player takes part in the
    competition if its total score is higher than the qualifier's; with
    `everyone`, all the players that can be loaded take part, the qualifier
    included. Prints who can run and who can't, and writes the list of the
    competitors in `competitors.json`, in the directory of the deals, for
    `play` and `rank`.

    Each run plays all the players again, and keeps no result: only the
    previous `competitors.json`, if any, is kept, renamed with the date and
    time (see `back_up_qualification`).
    """

    if not has_deals(deals_dir):
        # The qualifying deals, as `prepare-deal` with the default options file
        logger.info("No deals in %s: preparing %d", deals_dir, QUALIFYING_DEALS)
        options = load_options()
        warn_if_random(options)
        prepare_deal(options, QUALIFYING_DEALS, deals_dir)
    deal_dirs = find_deals(deals_dir)[:QUALIFYING_DEALS]
    if len(deal_dirs) < QUALIFYING_DEALS:
        logger.warning(
            "Only %d deals: the qualification should use %d",
            len(deal_dirs),
            QUALIFYING_DEALS,
        )
    first_options = Options.load(deal_dirs[0] / "sweepstone.json")
    jobs = jobs or max_parallel_matches(first_options)
    qualifier_id = qualifier_path.parent.name
    try:
        qualifier, _ = check_submission(qualifier_path, first_options)
    except RuntimeError as problem:
        raise ValueError(f"Can't load the qualifier {qualifier_path} ({problem})")

    problems = dict()
    submissions = find_submissions(submissions_dir, first_options, jobs, problems)
    # The qualifier does not play against itself
    submissions.pop(qualifier_id, None)
    problems.pop(qualifier_id, None)
    excluded = {s: f"can't be loaded: {problem}" for s, problem in problems.items()}
    teams = group_by_name(submissions, qualifier, excluded)
    paths = {name: submissions[team[0]].path for name, team in teams.items()}
    paths[qualifier] = qualifier_path

    back_up_qualification(deals_dir)
    # One round on each deal
    pairs = ((name, qualifier) for name in teams)
    results = Results()
    for result in play_matches(pairs, deal_dirs, paths, jobs, rounds=1, save=False):
        results.add(result)

    deals = [d.name for d in deal_dirs]
    scores = qualifying_totals(results.games, qualifier, deals)
    competitors = {qualifier: str(qualifier_path)} if everyone else dict()
    for name, team in sorted(teams.items()):
        total, other = scores[name]
        if total > other or everyone:
            competitors[name] = str(paths[name])
        else:
            for submission in team:
                excluded[submission] = f"does not beat {qualifier} ({total} - {other})"
    players = {s: found.name for s, found in submissions.items()}
    players[qualifier_id] = qualifier
    qualification = Qualification(
        qualifier=qualifier,
        deals=deals,
        players=dict(sorted(players.items())),
        competitors=dict(sorted(competitors.items())),
        excluded=dict(sorted(excluded.items())),
        scores={name: scores[name] for name in sorted(teams)},
    )
    qualification.save(deals_dir)
    show_qualification(qualification)
    return qualification


def back_up_qualification(deals_dir: Path) -> None:
    """Renames the last `competitors.json` with the date and time, if any.

    For example, it becomes `competitors-20261208-131500.json`.
    """

    path = deals_dir / COMPETITORS_FILE
    if path.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = _unused(path.with_name(f"{path.stem}-{stamp}{path.suffix}"))
        path.rename(backup)
        logger.info("Previous list of competitors kept as %s", backup)


def _unused(path: Path) -> Path:
    """Returns `path`, or, if it exists, the first `path-N` that does not."""
    candidate, number = path, 1
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}-{number}{path.suffix}")
        number += 1
    return candidate


def qualifying_totals(
    results: Iterable[GameResult], qualifier: str, deals: Iterable[str]
) -> dict[str, tuple[int, int]]:
    """Returns, for each opponent of `qualifier`, its total and the qualifier's.

    Only the games on `deals` count.
    """

    deals = set(deals)
    totals: dict[str, tuple[int, int]] = dict()
    for result in results:
        if result.deal not in deals or qualifier not in result.players:
            continue
        side = 1 - result.players.index(qualifier)
        total, other = totals.get(result.players[side], (0, 0))
        totals[result.players[side]] = (
            total + result.scores[side],
            other + result.scores[1 - side],
        )
    return totals


def show_qualification(qualification: Qualification) -> None:
    """Prints who can run in the competition, and who can't."""

    qualifier = qualification.qualifier
    table = Table(title=f"Qualification against {qualifier}")
    for column in ("Submission", "Player", "Score", qualifier, "Outcome"):
        justify = "right" if column in ("Score", qualifier) else "left"
        table.add_column(column, justify=justify)
    submissions = sorted(qualification.players.keys() | qualification.excluded.keys())
    for submission in submissions:
        name = qualification.players.get(submission, "")
        total, other = qualification.scores.get(name, ("", ""))
        if submission in qualification.excluded:
            reason = qualification.excluded[submission]
            outcome = f"[red]can't run[/red]: {reason}"
        elif name in qualification.competitors:
            outcome = "[green]can run[/green]"
            if name == qualifier:
                outcome += ", as the player to beat"
        else:
            # The qualifier, when it does not take part
            continue
        table.add_row(submission, name, str(total), str(other), outcome)
    Console().print(table)


# play


def play(deals_dir: Path, jobs: int | None = None) -> None:
    """Plays all the matches between the competitors, on all the deals.

    The competitors are those of `competitors.json`, written by `qualify`,
    known by their NAMEs. Runs `jobs` matches in parallel, each on its own
    CPUs; by default, as many as the CPUs allow.
    """

    deal_dirs = find_deals(deals_dir)
    competitors = Qualification.load(deals_dir).competitors
    paths = {name: Path(path) for name, path in competitors.items()}
    jobs = jobs or max_parallel_matches(Options.load(deal_dirs[0] / "sweepstone.json"))
    play_matches(combinations(sorted(paths), 2), deal_dirs, paths, jobs)


# rank


def read_results(deals_dir: Path) -> Results:
    """Reads the results of all the matches on all the deals."""

    results = Results()
    for path in sorted(deals_dir.glob("*/* - *.json")):
        results.add(json.loads(path.read_text(encoding="utf-8")))
    return results


def compute_ranking(players: Iterable[str], results: Iterable[GameResult]) -> Ranking:
    """Sums the points of the games that count, as docs/tournament.md describes.

    A deal that a player forfeited on is removed from the pool. A player that
    forfeited on two deals or more is removed from the competition, and the
    deals removed only because of it are valid again. Each player left scores
    the games on the deals left, against the players left.
    """

    results = list(results)
    forfeits = {player: set() for player in players}
    for result in results:
        for player in result.forfeited:
            forfeits[player].add(result.deal)
    removed = {player for player, deals in forfeits.items() if len(deals) >= 2}
    void_deals = set().union(
        *(deals for player, deals in forfeits.items() if player not in removed)
    )

    points = {player: 0 for player in forfeits if player not in removed}
    games = dict.fromkeys(points, 0)
    for result in results:
        if result.deal in void_deals or removed.intersection(result.players):
            continue
        for player, score in zip(result.players, result.scores):
            points[player] += score
            games[player] += 1
    return Ranking(points, games, forfeits, removed, void_deals)


def rank(deals_dir: Path) -> Ranking:
    """Reads the results of the competitors, and ranks them."""

    results = read_results(deals_dir)
    qualification = Qualification.load(deals_dir)
    # The others, the qualifier included, are as if never submitted
    players = set(qualification.competitors)
    games = [r for r in results.games if players.issuperset(r.players)]
    ranking = compute_ranking(sorted(players), games)
    show_ranking(ranking, results, qualification)
    return ranking


def show_ranking(
    ranking: Ranking, results: Results, qualification: Qualification
) -> None:
    """Prints the players left in the competition, sorted by points."""

    for player in sorted(ranking.removed):
        deals = ", ".join(sorted(ranking.forfeits[player]))
        logger.warning("%s is removed: it forfeited on deals %s", player, deals)
    if ranking.void_deals:
        logger.warning(
            "Deals removed from the pool: %s", ", ".join(sorted(ranking.void_deals))
        )

    table = Table(title="Sweepstone")
    for column in ("#", "Player", "Submission", "Points", "Games", "Forfeits"):
        table.add_column(
            column, justify="left" if column in ("Player", "Submission") else "right"
        )
    table.add_column("Mean move", justify="right")
    table.add_column("Max move", justify="right")
    order = sorted(ranking.points, key=lambda p: ranking.points[p], reverse=True)
    for position, player in enumerate(order, start=1):
        times = results.move_times.get(player, MoveTimes())
        table.add_row(
            str(position),
            player,
            ", ".join(qualification.submissions_of(player)),
            str(ranking.points[player]),
            str(ranking.games[player]),
            str(len(ranking.forfeits[player])),
            f"{1000 * times.total / max(times.count, 1):.1f} ms",
            f"{1000 * times.max:.1f} ms",
        )
    Console().print(table)


# The command line

app = typer.Typer(help=__doc__, add_completion=False, no_args_is_help=True)
GAMES = "Options of the games (each one overrides the one in the options file)"


@app.callback()
def common_options(
    ctx: typer.Context,
    verbose: Annotated[
        bool, typer.Option("-v", "--verbose", help="Log every game.")
    ] = False,
    deals: Annotated[
        Path,
        typer.Option(
            "-d", "--deals", metavar="DIR", help="The directory of the deals."
        ),
    ] = DEFAULT_DEALS,
) -> None:
    """Sets the options of all the steps, which come before the step."""
    if verbose:
        logger.setLevel(logging.DEBUG)
    ctx.obj = deals


@app.command("prepare-deal")
def prepare_deal_command(
    ctx: typer.Context,
    num_deals: Annotated[
        int,
        typer.Option(
            "-n",
            "--num-deals",
            min=1,
            metavar="N",
            help="The number of deals to add to the pool.",
        ),
    ] = DEFAULT_NUM_DEALS,
    options_file: Annotated[
        Path | None,
        typer.Option(
            "-o",
            "--options",
            metavar="FILE",
            show_default=str(DEFAULT_OPTIONS),
            help="JSON file with the options of the games.",
        ),
    ] = None,
    num_cards: Annotated[
        int | None,
        typer.Option(
            metavar="N",
            rich_help_panel=GAMES,
            help="The cards in the deck of random deals.",
        ),
    ] = None,
    discarded: Annotated[
        int | None,
        typer.Option(
            metavar="N",
            rich_help_panel=GAMES,
            help="The cards of random deals that are not dealt.",
        ),
    ] = None,
    deal: Annotated[
        str | None,
        typer.Option(
            metavar="FILE",
            rich_help_panel=GAMES,
            help="JSON file with the deal of all the games, or - for random deals.",
        ),
    ] = None,
    rounds: Annotated[
        int | None,
        typer.Option(
            "-r",
            "--rounds",
            min=1,
            metavar="R",
            rich_help_panel=GAMES,
            help=(
                "The rounds each pair of players plays on each deal; in each "
                "round, each player moves first once."
            ),
        ),
    ] = None,
    seed: Annotated[
        str | None,
        typer.Option(
            metavar="N",
            rich_help_panel=GAMES,
            help="The seed of the random deals, or none for a different pool each run.",
        ),
    ] = None,
    timeout_load: Annotated[
        float | None,
        typer.Option(
            metavar="SECONDS",
            rich_help_panel=GAMES,
            help="The time to load a player, __init__ included.",
        ),
    ] = None,
    timeout_game_start: Annotated[
        float | None,
        typer.Option(
            metavar="SECONDS", rich_help_panel=GAMES, help="The time of game_start."
        ),
    ] = None,
    timeout_play: Annotated[
        float | None,
        typer.Option(
            metavar="SECONDS", rich_help_panel=GAMES, help="The time of each move."
        ),
    ] = None,
    timeout_game_end: Annotated[
        float | None,
        typer.Option(
            metavar="SECONDS", rich_help_panel=GAMES, help="The time of game_end."
        ),
    ] = None,
    memory_limit: Annotated[
        str | None,
        typer.Option(
            metavar="GIB",
            rich_help_panel=GAMES,
            help="The memory of each player, or none for no limit.",
        ),
    ] = None,
    cpus: Annotated[
        str | None,
        typer.Option(
            metavar="N",
            rich_help_panel=GAMES,
            help="The CPUs of each player, or none for no limit.",
        ),
    ] = None,
    debug: Annotated[
        bool | None,
        typer.Option(
            "--debug/--no-debug",
            rich_help_panel=GAMES,
            help="Show the players the hidden cards.",
        ),
    ] = None,
) -> None:
    """Adds deals to the pool, with the options of the games."""
    with _errors_reported():
        options = read_options(
            options_file,
            num_cards=num_cards,
            discarded=discarded,
            deal=deal,
            rounds=rounds,
            seed=seed,
            timeout_load=timeout_load,
            timeout_game_start=timeout_game_start,
            timeout_play=timeout_play,
            timeout_game_end=timeout_game_end,
            memory_limit=memory_limit,
            cpus=cpus,
            debug=debug,
        )
        warn_if_random(options)
        prepare_deal(options, num_deals, ctx.obj)


# The number of matches in parallel, an option of qualify and play
Jobs = Annotated[
    int | None,
    typer.Option(
        "-j",
        "--jobs",
        min=1,
        metavar="N",
        show_default="as many as the CPUs allow",
        help="The matches to run in parallel.",
    ),
]


@app.command("qualify")
def qualify_command(
    ctx: typer.Context,
    submissions: Annotated[
        Path, typer.Argument(help="The directory of the submissions.")
    ] = DEFAULT_SUBMISSIONS,
    jobs: Jobs = None,
    qualifier: Annotated[
        Path,
        typer.Option("-g", "--qualifier", metavar="FILE", help="The player to beat."),
    ] = DEFAULT_SUBMISSIONS / DEFAULT_QUALIFIER / PLAYER_FILE,
    everyone: Annotated[
        bool,
        typer.Option(
            "-a",
            "--all",
            help=(
                "Let all the submissions that can be loaded run, whatever their "
                "score, the player to beat included."
            ),
        ),
    ] = False,
) -> None:
    """Plays each submission against the qualifier, and lists who can run."""
    _warn_if_not_linux()
    with _errors_reported():
        qualify(submissions, ctx.obj, qualifier, jobs, everyone=everyone)


@app.command("play")
def play_command(ctx: typer.Context, jobs: Jobs = None) -> None:
    """Plays all the matches between the competitors."""
    _warn_if_not_linux()
    with _errors_reported():
        play(ctx.obj, jobs)


@app.command("rank")
def rank_command(ctx: typer.Context) -> None:
    """Prints the ranking."""
    with _errors_reported():
        rank(ctx.obj)


def _warn_if_not_linux() -> None:
    """Warns that the limits of the players are not enforced."""
    if sys.platform != "linux":
        logger.warning(
            "The memory and CPU limits are enforced only on Linux, not on %s",
            sys.platform,
        )


@contextmanager
def _errors_reported() -> Iterator[None]:
    """Reports an error of the files or of the options, and exits."""
    try:
        yield
    except (OSError, TypeError, ValueError) as problem:
        logger.error("%s", problem)
        raise typer.Exit(code=1) from problem


def load_options(path: Path | None = None) -> Options:
    """Reads the options of the games from `path`, or from `sweepstone.json`.

    Without `path`, a missing `sweepstone.json` gives the default options.
    """
    if path is None and not DEFAULT_OPTIONS.exists():
        logger.info("No %s: using the default options", DEFAULT_OPTIONS)
        return Options()
    return Options.load(path or DEFAULT_OPTIONS)


def warn_if_random(options: Options) -> None:
    """Warns that, without a deal or a seed, each run makes different deals."""
    if options.deal is None and options.seed is None:
        logger.warning(
            "No deal and no seed in the options: the pool is random, "
            "and a new run would make a different one"
        )


def read_options(path: Path | None = None, **given: object) -> Options:
    """Reads the options file, then applies the options of the command line.

    `given` holds the options of the games of the command line, by name, such
    as `num_cards` or `timeout_play`; `None` stands for an option not given.
    `seed`, `memory_limit` and `cpus` are text, a number or `none`; `deal` is
    the name of a JSON file, or `-` for random deals.
    """

    options = load_options(path)
    given = {key: value for key, value in given.items() if value is not None}
    changes = {
        key: given[key]
        for key in ("num_cards", "discarded", "rounds", "debug")
        if key in given
    }
    for key in ("seed", "memory_limit", "cpus"):
        if key in given:
            changes[key] = _number_or_none(str(given[key]))
    if "deal" in given:
        changes["deal"] = None if given["deal"] == "-" else Deal.load(given["deal"])
    if changes.get("deal", options.deal) is not None and (
        "num_cards" in changes or "discarded" in changes
    ):
        raise ValueError(
            "--num-cards and --discarded set the size of random deals, but there "
            "is a fixed deal: add --deal - for random deals"
        )
    timeouts = {
        timeout.name: given[f"timeout_{timeout.name}"]
        for timeout in fields(Timeouts)
        if f"timeout_{timeout.name}" in given
    }
    if timeouts:
        changes["timeouts"] = replace(options.timeouts, **timeouts)
    return replace(options, **changes)


def _number_or_none(text: str) -> int | float | None:
    """Converts a value of the command line: a number, or `none`."""
    if text.lower() == "none":
        return None
    try:
        return int(text)
    except ValueError:
        return float(text)


if __name__ == "__main__":
    app()
