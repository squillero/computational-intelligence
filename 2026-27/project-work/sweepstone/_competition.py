# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""The competition: the matches between the competitors, and the ranking."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from itertools import combinations
from pathlib import Path

from rich.console import Console
from rich.table import Table

from sweepstone._deals import find_deals
from sweepstone._logger import sweepstone_logger as logger
from sweepstone._match_runner import max_parallel_matches
from sweepstone._matches import (
    GameResult,
    MoveTimes,
    Results,
    play_matches,
    read_results,
)
from sweepstone._options import Options
from sweepstone._qualification import Qualification

__all__ = ["Ranking", "compute_ranking", "play", "rank"]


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


def play(deals_dir: Path, options: Options, jobs: int | None = None) -> None:
    """Plays all the matches between the competitors, on all the deals.

    The options of the games are `options`, with those of each deal.

    The competitors are those of `submissions.json`, written by `qualify`,
    known by their NAMEs; it stops if the code of one of them changed after
    the qualification. Runs `jobs` matches in parallel, each on its own
    CPUs; by default, as many as the CPUs allow.
    """

    deal_dirs = find_deals(deals_dir)
    qualification = Qualification.load(deals_dir)
    qualification.check_signatures()
    paths = qualification.competitor_paths()
    if len(paths) < 2:
        logger.warning(
            "%d competitors: no match to play; run qualify with --all to let "
            "all the players run",
            len(paths),
        )
    jobs = jobs or max_parallel_matches(options)
    play_matches(combinations(sorted(paths), 2), deal_dirs, paths, options, jobs)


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
    """Reads the results of the competitors, and ranks them.

    The title of the ranking holds the day of the most recent result it uses.

    Raises
    ------
    FileNotFoundError
        If no match between the competitors has been played yet.
    """

    qualification = Qualification.load(deals_dir)
    results = read_results(deals_dir)
    # The others, the qualifier included, are as if never submitted
    players = set(qualification.competitors)
    if not players:
        raise ValueError(
            f"No competitors in {deals_dir}: no player beats "
            f"{qualification.qualifier}; run qualify with --all to let all the "
            "players run"
        )
    games = [r for r in results.games if players.issuperset(r.players)]
    expected = {
        (deal.name, pair)
        for deal in find_deals(deals_dir)
        for pair in combinations(sorted(players), 2)
    }
    played = {(game.deal, game.players) for game in games}
    if expected and not expected & played:
        raise FileNotFoundError(
            f"No results of the competitors in {deals_dir}: run play first"
        )
    if missing := expected - played:
        logger.warning(
            "%d of the %d matches are not played yet, and don't count: run "
            "play to play them",
            len(missing),
            len(expected),
        )
    ranking = compute_ranking(sorted(players), games)
    # The day of the last result in the ranking
    times = [results.played[match] for match in played]
    day = max(times).date() if times else date.today()
    show_ranking(ranking, results, qualification, day)
    return ranking


def show_ranking(
    ranking: Ranking, results: Results, qualification: Qualification, day: date
) -> None:
    """Prints the players left in the competition, sorted by points.

    The title holds `day`, when the competition was played.
    """

    for player in sorted(ranking.removed):
        deals = ", ".join(sorted(ranking.forfeits[player]))
        logger.warning("%s is removed: it forfeited on deals %s", player, deals)
    if ranking.void_deals:
        logger.warning(
            "Deals removed from the pool: %s", ", ".join(sorted(ranking.void_deals))
        )

    # Such as "Wednesday, December 9 2026", without a leading zero on any OS
    title = f"Sweepstone Competition on {day:%A, %B} {day.day} {day.year}"
    table = Table(title=title)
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
