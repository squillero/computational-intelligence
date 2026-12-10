# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""What is known of the players: the list, and the games of each."""

from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.text import Text

from sweepstone._deals import deal_number
from sweepstone._matches import MoveTimes, read_matches_of
from sweepstone._qualification import (
    NOT_QUALIFIED,
    QUALIFIED,
    Qualification,
    declared_name,
    invalid_player,
)
from sweepstone._signature import PLAYER_FILE

__all__ = ["UNKNOWN_NAME", "show_player", "show_players", "show_qualification"]

# The NAME shown for a submission whose player has none that can be read
UNKNOWN_NAME = "Unknown soldier"
# After the NAME of the qualifier
QUALIFIER_MARK = Text("*", style="bold bright_yellow")


def show_players(qualification: Qualification) -> None:
    """Prints the players, by NAME, with their ids, submissions, and who qualified.

    The id of a player, a number, stands for its NAME in `play --player`.
    Qualified is a green tick for the competitors, a red cross for the
    others, and for the submissions that can't be loaded. The qualifier is
    marked with `QUALIFIER_MARK`, which a note under the table explains.

    The submissions that can't be loaded, and so are no player, come last,
    by the name of their directory, with the NAME in their code, read
    without running it (see `declared_name`), or `UNKNOWN_NAME`; both in italics.
    """

    Console().print(_players_table(qualification, "Players", scores=False))


def show_qualification(qualification: Qualification) -> None:
    """Prints who qualified for the competition, ✔, and who didn't, ✘, not why.

    As `show_players`, with the total of each player in the qualification,
    and that of the qualifier in the same games, but for the qualifier,
    which plays against all the others, and so has no row, and no mark. Why a player didn't
    qualify is in `submissions.json`, and `info --player` shows it.
    """

    title = f"Qualification against {qualification.qualifier}"
    Console().print(_players_table(qualification, title, scores=True))


def _players_table(qualification: Qualification, title: str, scores: bool) -> Table:
    """Returns the table of the players, with their scores if `scores`.

    With `scores`, the qualifier, the opponent of all the others, is not
    listed, so it needs no mark.
    """

    caption = None if scores else Text.assemble(QUALIFIER_MARK, " the qualifier")
    table = Table(
        title=title,
        caption=caption,
        caption_justify="left",
        # As wide as the title, at least, so that it fits on one line
        min_width=len(title),
    )
    table.add_column("ID", justify="right")
    for column in ("Player", "Submission"):
        table.add_column(column)
    if scores:
        table.add_column("Score", justify="right")
        table.add_column(qualification.qualifier, justify="right")
    table.add_column("Qualified", justify="center")
    for id_, name in qualification.player_ids().items():
        if scores and name == qualification.qualifier:
            continue
        row = [id_, _name(name, qualification)]
        row.append(Text(", ".join(qualification.players[name])))
        if scores:
            # None for a player that played no game
            totals = qualification.qualification.get(name)
            row += [f"{total:,}" for total in totals] if totals else ["", ""]
        table.add_row(*row, _qualified(name, qualification))
    for submission in sorted(qualification.rejected):
        # No id, and the name and submission in italics: it is no player
        name = Text(_rejected_name(submission, qualification), style="italic")
        row = ["", name, Text(submission, style="italic")]
        table.add_row(*row, *(["", ""] if scores else []), NOT_QUALIFIED)
    return table


def show_player(deals_dir: Path, qualification: Qualification, player: str) -> None:
    """Prints what is known of a player, and all its games.

    `player` is given by NAME, id, or submission (see `player_name`); a
    submission that can't be loaded, also by the NAME in its code. First
    its id, NAME, submissions, whether it qualified, its score in the
    qualification, and why it can't run, if so; then each game saved for
    it, on every deal, against every other player, the qualifier included,
    with why a side forfeited, if it did; last, its games, points, deals
    forfeited, and the mean and longest time of its moves, over all those
    games. A submission that can't be loaded
    has only why.

    Raises
    ------
    ValueError
        If `player` is neither a player nor a submission, as `info` lists them.
    """

    console = Console()
    name = qualification.player_name(player)
    if name not in qualification.players:
        submissions = qualification.rejected_submissions(player)
        if not submissions:
            raise ValueError(invalid_player(player))
        for submission in submissions:
            console.print(
                Text.assemble(
                    (_rejected_name(submission, qualification), "italic"),
                    ", the submission ",
                    (submission, "bold"),
                    ", is no player: ",
                    qualification.rejected[submission],
                ),
                highlight=False,
            )
        return

    ids = {n: id_ for id_, n in qualification.player_ids().items()}
    console.print(
        Text.assemble(
            f"{ids[name]}. ",
            _name(name, qualification),
            ", by ",
            ", ".join(qualification.players[name]),
            ", qualified: ",
            Text.from_markup(_qualified(name, qualification)),
        ),
        highlight=False,
    )
    if why := _qualification_line(name, qualification):
        console.print(why, highlight=False)

    games, points, forfeits, times = 0, 0, set(), MoveTimes()
    title = f"The games of {name}"
    table = Table(title=title, min_width=len(title))
    # The opponent, and its score after that of the player, under the same name
    columns = (
        ("Deal", "right"),
        ("Opponent", "left"),
        ("Round", "right"),
        ("First", "left"),
        ("Score", "right"),
        ("Opponent", "right"),
    )
    for column, justify in columns:
        table.add_column(column, justify=justify)
    table.add_column("Notes")
    matches = read_matches_of(deals_dir, name, qualification.player_signatures())
    for match in matches:
        [other] = set(match["players"]) - {name}
        times.add(MoveTimes(**match["move_times"][name]))
        # By round, the game it moved first in first
        order = sorted(match["games"], key=lambda g: (g["round"], g["first"] != name))
        for game in order:
            mine, theirs = game["scores"][name], game["scores"][other]
            games, points = games + 1, points + mine
            style = "green" if mine > theirs else "red" if mine < theirs else ""
            reasons = game.get("reasons", dict())
            notes = Text()
            # The score of a side that forfeited is not available: na
            score, other_score = Text(f"{mine:,}", style=style), Text(f"{theirs:,}")
            if name in game["forfeited"]:
                why = reasons.get(name) or "no reason saved"
                forfeits.add(match["deal"])
                score = Text("na", style="red")
                notes.append(f"Forfeited: {why}", style="red")
            if other in game["forfeited"]:
                why = reasons.get(other) or "no reason saved"
                # Dim, as the note that says why
                other_score = Text("na", style="dim")
                if notes:
                    notes.append("; ")
                notes.append(f"Opponent forfeited: {why}", style="dim")
            table.add_row(
                deal_number(match["deal"]),
                Text(other),
                str(game["round"]),
                "yes" if game["first"] == name else "",
                score,
                other_score,
                notes,
            )
    if not games:
        console.print("No games saved yet")
        return
    console.print(table)
    summary = Table()
    for column in ("Games", "Points", "Forfeits", "Mean move", "Max move"):
        summary.add_column(column, justify="right")
    # Numbers with a comma every three digits, such as 12,345
    summary.add_row(
        f"{games:,}",
        f"{points:,}",
        f"{len(forfeits):,}",
        f"{1000 * times.total / max(times.count, 1):,.1f} ms",
        f"{1000 * times.max:,.1f} ms",
    )
    console.print(summary)


def _name(name: str, qualification: Qualification) -> Text:
    """Returns a NAME as text, not markup, marked if it is the qualifier."""
    shown = Text(name)
    if name == qualification.qualifier:
        shown.append_text(QUALIFIER_MARK)
    return shown


def _qualified(name: str, qualification: Qualification) -> str:
    """Returns a green tick if a player is a competitor, else a red cross."""
    return QUALIFIED if name in qualification.competitors else NOT_QUALIFIED


def _rejected_name(submission: str, qualification: Qualification) -> str:
    """Returns the NAME in the code of a submission that can't be loaded."""
    path = Path(qualification.submissions) / submission / PLAYER_FILE
    return declared_name(path) or UNKNOWN_NAME


def _qualification_line(name: str, qualification: Qualification) -> Text | None:
    """Returns the score of a player in the qualification, and why it is out."""

    qualifier = qualification.qualifier
    parts = list()
    if name == qualifier:
        parts.append("the player to beat")
    if scores := qualification.qualification.get(name):
        total, other = scores
        parts.append(f"qualification {total:,} - {other:,} against {qualifier}")
    if why := qualification.excluded.get(name):
        parts.append(f"can't run: {why}")
    if not parts:
        return None
    line = "; ".join(parts)
    return Text(line[0].upper() + line[1:])
