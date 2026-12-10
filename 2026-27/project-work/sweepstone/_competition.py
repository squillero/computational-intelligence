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

from rich import box
from rich.console import Console, ConsoleOptions, RenderResult
from rich.measure import Measurement
from rich.table import Table
from rich.text import Text

from sweepstone._deals import find_deals
from sweepstone._logger import player_color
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
from sweepstone._qualification import MAX_FORFEITS, Qualification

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


def play(
    deals_dir: Path,
    options: Options,
    jobs: int | None = None,
    *,
    deals: Iterable[str] = (),
    players: Iterable[str] = (),
    force: bool = False,
) -> None:
    """Plays all the matches between the competitors, on all the deals.

    The options of the games are `options`, with those of each deal.

    The competitors are those of `submissions.json`, written by `qualify`,
    known by their NAMEs; it stops if the code of one of them changed after
    the qualification. Runs `jobs` matches in parallel, each on its own
    CPUs; by default, as many as the CPUs allow. The matches already played
    by the same code, the qualifying ones included, whatever the NAMEs of
    their players then, are not played again: only the rounds they lack are
    (see `play_matches`).

    With `deals`, the names of their directories, or `players`, one or two
    competitors, by NAME, id, or submission (see `Qualification.player_name`),
    only the matches on those deals, and of those players, are played: one
    player against all the others; two, only against each other.
    With `force`, the matches, those chosen or all of them, are played from
    the first round, even if already played, and replace the ones saved.

    Raises
    ------
    ValueError
        If a deal or a player is not one of the competition, or if there are
        more than two players.
    """

    deals, players = list(deals), list(players)
    deal_dirs = find_deals(deals_dir)
    qualification = Qualification.load(deals_dir)
    qualification.check_signatures()
    paths = qualification.competitor_paths()
    chosen = {qualification.player_name(player) for player in players}
    if deals:
        deal_dirs = _chosen_deals(deal_dirs, deals, deals_dir)
    pairs = list(combinations(sorted(paths), 2))
    if chosen:
        pairs = _chosen_pairs(pairs, chosen, set(paths))
    elif len(paths) < 2:
        logger.warning(
            "%d competitors: no match to play; run qualify with --all to let "
            "all the players run",
            len(paths),
        )
    jobs = jobs or max_parallel_matches(options)
    play_matches(
        pairs,
        deal_dirs,
        paths,
        options,
        jobs,
        qualification.player_signatures(),
        again=force,
    )


def _chosen_deals(
    deal_dirs: list[Path], deals: list[str], deals_dir: Path
) -> list[Path]:
    """Returns the directories of `deals`, given as `007` or `7`, in order."""

    chosen = list()
    for deal in deals:
        # The names of the deals are numbers, so 7 is 007
        found = [d for d in deal_dirs if deal.isdigit() and int(d.name) == int(deal)]
        if not found:
            names = ", ".join(d.name for d in deal_dirs)
            raise ValueError(f"No deal {deal!r} in {deals_dir}: use one of {names}")
        chosen.extend(found)
    return [d for d in deal_dirs if d in chosen]


def _chosen_pairs(
    pairs: list[tuple[str, str]], players: set[str], competitors: set[str]
) -> list[tuple[str, str]]:
    """Returns the pairs with all of `players`, at most two competitors."""

    if unknown := players - competitors:
        raise ValueError(
            f"Not a competitor: {', '.join(repr(p) for p in sorted(unknown))}; "
            "use the NAME of a competitor, as the command players lists them"
        )
    if len(players) > 2:
        raise ValueError(
            f"{len(players)} players given, but a match has two: give at most two"
        )
    return [pair for pair in pairs if players.issubset(pair)]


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
    removed = {
        player for player, deals in forfeits.items() if len(deals) >= MAX_FORFEITS
    }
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


def rank(deals_dir: Path, options: Options, *, bar: bool = False) -> Ranking:
    """Reads the results of the competitors, and ranks them.

    The matches of the competitors are found by the signatures of their
    code, and shown by their NAMEs, both from `submissions.json`. Only the
    games of the rounds of each deal count, as `options` and its
    `deal.json` give them, and only from the matches that have them all.
    The title of the ranking holds the day of the most recent result it uses.
    With `bar`, the ranking is a bar graph of the points, not a table.

    Raises
    ------
    FileNotFoundError
        If no match between the competitors has been played yet.
    """

    qualification = Qualification.load(deals_dir)
    # The others, the qualifier included, are as if never submitted
    players = set(qualification.competitors)
    # Found by the signatures of their code, shown by their NAMEs
    signatures = qualification.player_signatures()
    results = read_results(
        deals_dir, options, {name: signatures[name] for name in players}
    )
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
    for player in sorted(ranking.removed):
        deals = ", ".join(sorted(ranking.forfeits[player]))
        logger.warning("%s is removed: it forfeited on deals %s", player, deals)
    if ranking.void_deals:
        logger.warning(
            "Deals removed from the pool: %s", ", ".join(sorted(ranking.void_deals))
        )
    if bar:
        show_bars(ranking, day)
    else:
        show_ranking(ranking, results, qualification, day)
    return ranking


def _title(day: date) -> str:
    """Returns the title of the ranking, with `day`, when it was played."""
    # Such as "Wednesday, December 9 2026", without a leading zero on any OS
    return f"Sweepstone Competition on {day:%A, %B} {day.day} {day.year}"


def show_ranking(
    ranking: Ranking, results: Results, qualification: Qualification, day: date
) -> None:
    """Prints the players left in the competition, sorted by points.

    The title holds `day`, when the competition was played.
    """

    table = Table(title=_title(day))
    for column in ("#", "Player", "Submission", "Points", "Games", "Forfeits"):
        table.add_column(
            column, justify="left" if column in ("Player", "Submission") else "right"
        )
    table.add_column("Mean move", justify="right")
    table.add_column("Max move", justify="right")
    order = sorted(ranking.points, key=lambda p: ranking.points[p], reverse=True)
    for position, player in enumerate(order, start=1):
        times = results.move_times.get(player, MoveTimes())
        # Numbers with a comma every three digits, such as 12,345
        table.add_row(
            f"{position:,}",
            player,
            ", ".join(qualification.submissions_of(player)),
            f"{ranking.points[player]:,}",
            f"{ranking.games[player]:,}",
            f"{len(ranking.forfeits[player]):,}",
            f"{1000 * times.total / max(times.count, 1):,.1f} ms",
            f"{1000 * times.max:,.1f} ms",
        )
    Console().print(table)


def show_bars(ranking: Ranking, day: date) -> None:
    """Prints the points of the players left in the competition as bars.

    The players are sorted by points; each bar is in the color of its player,
    and the longest, of the first player, fills the width of the terminal.
    The title holds `day`, when the competition was played.
    """

    table = Table(title=_title(day), box=box.SIMPLE_HEAD, expand=True)
    table.add_column("Player")
    table.add_column("Points", justify="right")
    table.add_column("", ratio=1)
    order = sorted(ranking.points, key=lambda p: ranking.points[p], reverse=True)
    top = max([ranking.points[p] for p in order] + [0])
    for player in order:
        points = ranking.points[player]
        color = player_color(player)
        table.add_row(
            Text(player, style=f"bold {color}"),
            f"{points:,}",
            _Bar(max(points, 0) / top if top else 0, color),
        )
    Console().print(table)


class _Bar:
    """A bar as long as `fraction` of the width it is given, in `style`.

    The end of the bar is drawn in eighths of a character, so that bars with
    close values still look different.
    """

    # The blocks from one to seven eighths of a character wide
    PARTS = ("", "▏", "▎", "▍", "▌", "▋", "▊", "▉")

    def __init__(self, fraction: float, style: str) -> None:
        self._fraction = fraction
        self._style = style

    def __rich_console__(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        eighths = round(self._fraction * options.max_width * 8)
        full, part = divmod(eighths, 8)
        yield Text("█" * full + self.PARTS[part], style=self._style)

    def __rich_measure__(
        self, console: Console, options: ConsoleOptions
    ) -> Measurement:
        return Measurement(1, options.max_width)
