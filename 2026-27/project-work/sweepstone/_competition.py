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
    deal_number,
    play_matches,
    read_results,
)
from sweepstone._options import Options
from sweepstone._qualification import MAX_FORFEITS, Qualification, invalid_player

__all__ = ["Ranking", "compute_ranking", "play", "rank", "show_ranking"]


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

    With `deals`, their numbers, such as `7` or `007`, or several at once,
    such as `1,3,5`, or `players`, one or two
    competitors, by NAME, id, or submission (see `Qualification.player_name`),
    only the matches on those deals, and of those players, are played: one
    player against all the others; two, only against each other.
    With `force`, the matches, those chosen or all of them, are played from
    the first round, even if already played, and replace the ones saved.

    Raises
    ------
    ValueError
        If a deal or a player is not one of the competition, or if there are
        more than two players; a player that doesn't run is not a
        competitor, one that is none of the players not a valid id, player
        name, or submission (see `invalid_player`).
    """

    deals, players = list(deals), list(players)
    deal_dirs = find_deals(deals_dir)
    qualification = Qualification.load(deals_dir)
    qualification.check_signatures()
    paths = qualification.competitor_paths()
    chosen = {qualification.player_name(player) for player in players}
    for player in players:
        if qualification.player_name(player) not in qualification.players:
            raise ValueError(invalid_player(player))
    if deals:
        deal_dirs = _chosen_deals(deal_dirs, deals, deals_dir)
    pairs = list(combinations(sorted(paths), 2))
    if chosen:
        pairs = _chosen_pairs(pairs, chosen, set(paths))
    elif len(paths) < 2:
        logger.warning(
            "%d competitors: no match to play; run qualify with --no-qualifier to let "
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
    """Returns the directories of `deals`, given as `007` or `7`, in order.

    A deal may also be a list of deals, separated by commas, such as `1,3,5`.
    """

    chosen = list()
    for deal in (d.strip() for given in deals for d in given.split(",")):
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
            "use the NAME of a competitor, as the command info lists them"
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


def rank(
    deals_dir: Path,
    options: Options,
    *,
    bar: bool = False,
    deals: Iterable[str] = (),
    player: str | None = None,
) -> Ranking:
    """Reads the results of the competitors, and ranks them.

    The matches of the competitors are found by the signatures of their
    code, and shown by their NAMEs, both from `submissions.json`. Only the
    games of the rounds of each deal count, as `options` and its
    `deal.json` give them, and only from the matches that have them all.
    The title of the ranking holds the day of the most recent result it uses.
    With `bar`, the ranking is a bar graph of the points, not a table.

    With `deals`, given as `play` takes them (see `_chosen_deals`), only the
    games on those deals count, the forfeits too, as if the pool were only
    those deals.

    With `player`, a competitor, by NAME, id, or submission (see
    `Qualification.player_name`), it prints its points on each deal
    instead, by the same rules (see `show_deals_of`).

    Raises
    ------
    FileNotFoundError
        If no match between the competitors has been played yet.
    ValueError
        If there are no competitors, a deal is not one of the pool, or
        `player` is not a competitor.
    """

    qualification = Qualification.load(deals_dir)
    # The others, the qualifier included, are as if never submitted
    players = set(qualification.competitors)
    name = None
    if player is not None:
        name = qualification.player_name(player)
        if name not in qualification.players:
            raise ValueError(invalid_player(player))
        if name not in players:
            raise ValueError(
                f"Not a competitor: {player!r}; use a competitor, as the command "
                "info lists them"
            )
    # Found by the signatures of their code, shown by their NAMEs
    signatures = qualification.player_signatures()
    results = read_results(
        deals_dir, options, {name: signatures[name] for name in players}
    )
    if not players:
        raise ValueError(
            f"No competitors in {deals_dir}: no player beats "
            f"{qualification.qualifier}; run qualify with --no-qualifier to let all the "
            "players run"
        )
    deal_dirs = find_deals(deals_dir)
    chosen = None
    if deals := list(deals):
        deal_dirs = _chosen_deals(deal_dirs, deals, deals_dir)
        chosen = [deal.name for deal in deal_dirs]
    names = {deal.name for deal in deal_dirs}
    games = [
        r for r in results.games if players.issuperset(r.players) and r.deal in names
    ]
    expected = {
        (deal.name, pair)
        for deal in deal_dirs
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
    for removed in sorted(ranking.removed):
        deals = ", ".join(sorted(ranking.forfeits[removed]))
        logger.info("%s is removed: it forfeited on deals %s", removed, deals)
    if ranking.void_deals:
        logger.info(
            "Deals removed from the pool: %s", ", ".join(sorted(ranking.void_deals))
        )
    if name is None:
        show_ranking(ranking, qualification, day, bar=bar, deals=chosen)
    else:
        deal_names = [deal.name for deal in deal_dirs]
        show_deals_of(name, ranking, games, deal_names, day, bar=bar, chosen=chosen)
    return ranking


def show_deals_of(
    player: str,
    ranking: Ranking,
    games: Iterable[GameResult],
    deals: list[str],
    day: date,
    *,
    bar: bool = False,
    chosen: Iterable[str] | None = None,
) -> None:
    """Prints the points of `player` on each of `deals`, and their total.

    Only the games that count in `ranking` count (see `compute_ranking`):
    none on a deal removed from the pool, none against a player removed,
    and none at all if `player` is removed, as notes say. With `bar`, also
    a bar in the color of the player, the longest filling the width of the
    terminal. With `chosen`, the deals the ranking is restricted to, a note
    under the table lists them.
    """

    points = dict.fromkeys(deals, 0)
    counted = dict.fromkeys(deals, 0)
    played = dict.fromkeys(deals, 0)
    for game in games:
        if player not in game.players:
            continue
        played[game.deal] += 1
        if game.deal in ranking.void_deals or ranking.removed.intersection(
            game.players
        ):
            continue
        counted[game.deal] += 1
        points[game.deal] += game.scores[game.players.index(player)]

    title = f"{player} in the {_title(day)}"
    notes = list()
    if chosen is not None:
        notes.append(f"Only on deals {', '.join(deal_number(d) for d in chosen)}")
    if player in ranking.removed:
        forfeits = ", ".join(deal_number(d) for d in sorted(ranking.forfeits[player]))
        notes.append(f"{player} is removed: it forfeited on deals {forfeits}")
    table = Table(
        title=title,
        caption="\n".join(notes) or None,
        caption_justify="left",
        show_footer=True,
        expand=bar,
        min_width=len(title),
    )
    total = ranking.points.get(player, 0)
    table.add_column("Deal", "Total", justify="right")
    table.add_column("Games", f"{sum(counted.values()):,}", justify="right")
    # Numbers with a comma every three digits, such as 12,345
    table.add_column("Points", f"{total:,}", justify="right")
    table.add_column("Notes")
    if bar:
        table.add_column("", ratio=1)
    top = max([*points.values(), 0])
    color = player_color(player)
    for deal in deals:
        if deal in ranking.void_deals:
            note = "removed from the pool"
        elif not played[deal]:
            note = "not played yet"
        else:
            note = ""
        row = [deal_number(deal), f"{counted[deal]:,}", f"{points[deal]:,}", note]
        if bar:
            row.append(_Bar(max(points[deal], 0) / top if top else 0, color))
        table.add_row(*row)
    Console().print(table)


def _title(day: date) -> str:
    """Returns the title of the ranking, with `day`, when it was played."""
    # Such as "Wednesday, December 9 2026", without a leading zero on any OS
    return f"Sweepstone Competition on {day:%A, %B} {day.day} {day.year}"


def show_ranking(
    ranking: Ranking,
    qualification: Qualification,
    day: date,
    *,
    bar: bool = False,
    deals: Iterable[str] | None = None,
) -> None:
    """Prints the players left in the competition, sorted by points.

    Each with its id, from `qualification`, and its points; with `bar`, also
    a bar in the color of the player, the longest, of the first player,
    filling the width of the terminal. The title holds `day`, when the
    competition was played. The other figures of a player, such as its
    games and the times of its moves, are shown by `info --player`. With
    `deals`, the names of their directories, the ranking is only on those,
    as a note under the table says.
    """

    title = _title(day)
    caption = None
    if deals is not None:
        caption = f"Only on deals {', '.join(deal_number(d) for d in deals)}"
    # As wide as the title, at least, so that it fits on one line
    table = Table(
        title=title,
        caption=caption,
        caption_justify="left",
        expand=bar,
        min_width=len(title),
    )
    table.add_column("ID", justify="right")
    table.add_column("Player")
    table.add_column("Points", justify="right")
    if bar:
        table.add_column("", ratio=1)
    order = sorted(ranking.points, key=lambda p: ranking.points[p], reverse=True)
    top = max([ranking.points[p] for p in order] + [0])
    for player in order:
        points = ranking.points[player]
        # Numbers with a comma every three digits, such as 12,345
        row = [str(qualification.ids[player]), Text(player), f"{points:,}"]
        if bar:
            color = player_color(player)
            row[1].stylize(f"bold {color}")
            row.append(_Bar(max(points, 0) / top if top else 0, color))
        table.add_row(*row)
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
