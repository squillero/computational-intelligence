# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""The qualification: who plays in the competition, and as which player."""

import ast
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, fields
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.text import Text

from sweepstone._deals import (
    find_deals,
    has_deals,
    load_deal,
)
from sweepstone._logger import sweepstone_logger as logger
from sweepstone._match_runner import check_submission, max_parallel_matches
from sweepstone._matches import GameResult, Results, Slots, play_matches
from sweepstone._options import Directories, Options, read_json, to_json
from sweepstone._signature import (
    PLAYER_FILE,
    differences,
    fingerprint,
    signature,
    tag,
)

__all__ = [
    "Qualification",
    "Submission",
    "find_submissions",
    "group_by_name",
    "qualify",
    "qualifying_totals",
    "show_players",
]

QUALIFYING_DEALS = 5
# A player that forfeits on this many deals is out, as in the competition
MAX_FORFEITS = 2
SUBMISSIONS_FILE = "submissions.json"
# The NAME shown for a submission whose player has none that can be read
UNKNOWN_NAME = "Unknown soldier"
# After the NAME of the qualifier, in `players`
QUALIFIER_MARK = Text("*", style="bold bright_yellow")
# Whether a player is qualified, in `players`
QUALIFIED, NOT_QUALIFIED = "[green]✔[/green]", "[red]✘[/red]"


@dataclass
class Qualification:
    """The outcome of the qualification, as written in `submissions.json`.

    A player is known by its `NAME`: the submissions whose player has the
    same `NAME` and the same code, those of a team, are one player. The
    submissions with the same `NAME` but different code are renamed, as
    `NAME (conflict_0x...)` (see `group_by_name`). A submission is known by
    its directory, the GitHub handle of the student.
    """

    qualifier: str  # the NAME of the player to beat
    submissions: str  # the directory of the submissions
    deals: list[str]
    # Each player that can be loaded, with its submissions, which are the
    # same code
    players: dict[str, list[str]]
    # The signature of the code of each submission (see `signature`)
    signatures: dict[str, str]
    # The NAMEs of the players that take part in the competition
    competitors: list[str]
    # Why each other player doesn't
    excluded: dict[str, str]
    # Why each submission that is not a player isn't
    rejected: dict[str, str]
    # The total score of each player that played, over all the games of
    # the qualification, and the qualifier's in the same games; with
    # `everyone`, the qualifier plays too, against itself
    qualification: dict[str, tuple[int, int]]

    @classmethod
    def load(cls, deals_dir: Path) -> Qualification:
        """Reads `submissions.json` from the directory of the deals."""
        path = deals_dir / SUBMISSIONS_FILE
        if not path.exists():
            raise FileNotFoundError(f"No {path}: run qualify first")
        data = read_json(path)
        known = {f.name for f in fields(cls)}
        if not isinstance(data, dict) or data.keys() != known:
            keys = data.keys() if isinstance(data, dict) else set()
            problems = [
                f"{what} {', '.join(sorted(names))}"
                for what, names in (
                    ("missing", known - keys),
                    ("unknown", keys - known),
                )
                if names
            ]
            raise ValueError(
                f"Invalid {path} ({'; '.join(problems) or 'not an object'}), maybe "
                "written by an older version or edited by hand: run qualify again"
            )
        return cls(**data)

    def save(self, deals_dir: Path) -> None:
        """Writes `submissions.json` in the directory of the deals."""
        path = deals_dir / SUBMISSIONS_FILE
        path.write_text(to_json(vars(self)), encoding="utf-8")

    def submissions_of(self, player: str) -> list[str]:
        """Returns the submissions of a player, more than one for a team."""
        return self.players[player]

    def player_ids(self) -> dict[str, str]:
        """Returns the NAME of each player, by its id: 1, 2, ..., by NAME.

        The ids are numbers, as text, and change only with the players.
        """

        return {str(n): name for n, name in enumerate(sorted(self.players), 1)}

    def player_name(self, player: str) -> str:
        """Returns the NAME of `player`, given by its NAME, id, or submission.

        A NAME wins over an id, and an id over a submission; what is none of
        them is returned as is.
        """

        if player in self.players:
            return player
        if player in (ids := self.player_ids()):
            return ids[player]
        for name, submissions in self.players.items():
            if player in submissions:
                return name
        return player

    def competitor_paths(self) -> dict[str, Path]:
        """Returns the `player.py` of each competitor, by NAME."""
        return {
            name: Path(self.submissions) / self.players[name][0] / PLAYER_FILE
            for name in self.competitors
        }

    def player_signatures(self) -> dict[str, str]:
        """Returns the signature of the code of each player, by NAME.

        The submissions of a team are the same code: that of the first one.
        """

        return {
            name: self.signatures[submissions[0]]
            for name, submissions in self.players.items()
        }

    def check_signatures(self) -> None:
        """Checks that the code of the competitors is still the qualified one.

        Raises
        ------
        ValueError
            If the code of a competitor changed after the qualification.
        """

        for name, path in self.competitor_paths().items():
            if not path.is_file():
                raise FileNotFoundError(
                    f"No {path}, the player of {name!r}: put it back, or run "
                    "qualify again, without it"
                )
            submission = self.players[name][0]
            if signature(fingerprint(path.parent)) != self.signatures[submission]:
                raise ValueError(
                    f"The code of {name!r}, in {path.parent}, changed after the "
                    "qualification: run qualify again, to play the new code"
                )


@dataclass(frozen=True)
class Submission:
    """A submission that can be loaded: its `player.py`, and its `NAME`."""

    path: Path
    name: str


def find_submissions(
    directory: Path,
    options: Options,
    jobs: int = 1,
    problems: dict[str, str] | None = None,
    ignored: dict[str, str] | None = None,
) -> dict[str, Submission]:
    """Returns each submission that can be loaded, by id.

    The id of a submission is the name of its directory; the other files in
    the directory are for the player's own use. A directory whose name starts
    with `_` is not a submission: it is ignored, said so with -v, and goes in
    `ignored`, if given, with the NAME of its player, read without running
    it (see `declared_name`). The
    submissions that can't be loaded are left out, and why goes in
    `problems`, if given. What a submission writes while loaded goes on the
    screen only with -vv, under its id.
    """

    paths = []
    for path in sorted(directory.glob(f"*/{PLAYER_FILE}")):
        if _is_ignored(path.parent):
            logger.info("Ignoring %s: its name starts with '_'", path.parent)
            if ignored is not None:
                directory = path.parent.name
                ignored[directory] = declared_name(path) or directory
        else:
            paths.append(path)
    with Slots(jobs) as slots:
        loaded = slots.map(lambda slot, path: _load(path, options, slot), paths)
    submissions = dict()
    for path, (name, problem) in zip(paths, loaded):
        if problem is None:
            submissions[path.parent.name] = Submission(path, name)
        else:
            # The reason is in the table only with --explain
            logger.info("Can't load %s (%s)", path, problem)
            if problems is not None:
                problems[path.parent.name] = problem
    return submissions


def declared_name(path: Path) -> str | None:
    """Returns the NAME of the `Player` in `path`, read without running it.

    That is, the string assigned to `NAME` in the body of the class
    `Player`; `None` if there is none, or the file can't be parsed.
    """

    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except OSError, SyntaxError, UnicodeDecodeError, ValueError:
        return None
    for node in tree.body:
        if not (isinstance(node, ast.ClassDef) and node.name == "Player"):
            continue
        for item in node.body:
            if isinstance(item, ast.Assign):
                targets = item.targets
            elif isinstance(item, ast.AnnAssign):
                targets = [item.target]
            else:
                continue
            is_name = any(isinstance(t, ast.Name) and t.id == "NAME" for t in targets)
            value = item.value
            if (
                is_name
                and isinstance(value, ast.Constant)
                and isinstance(value.value, str)
            ):
                return value.value
    return None


def _is_ignored(directory: Path) -> bool:
    """Tells whether a directory is ignored, not a submission, as `_name`."""
    return directory.name.startswith("_")


def _load(path: Path, options: Options, slot: int) -> tuple[str | None, str | None]:
    """Returns the NAME of a submission, or why it can't be loaded."""
    try:
        name, _ = check_submission(path, options, slot, label=path.parent.name)
    except RuntimeError as problem:
        return None, str(problem)
    return name, None


def group_by_name(
    submissions: dict[str, Submission],
    fingerprints: dict[str, dict[str, str]],
    rejected: dict[str, str],
) -> dict[str, list[str]]:
    """Groups the submissions by the NAME of their player: a team is one player.

    The submissions with the same NAME and the same code, as `fingerprints`
    tells, are a team, and the first one plays for all. If the code of the
    submissions with the same NAME differs, each group with the same code is
    a player, renamed with the tag of its signature, as
    `Greedor (conflict_0x...)`.

    Returns the players, each with its submissions.
    """

    by_name: dict[str, list[str]] = dict()
    for submission, found in sorted(submissions.items()):
        by_name.setdefault(found.name, []).append(submission)
    players: dict[str, list[str]] = dict()
    for name, team in by_name.items():
        by_code: dict[str, list[str]] = dict()
        for submission in team:
            by_code.setdefault(signature(fingerprints[submission]), []).append(
                submission
            )
        if len(by_code) == 1:
            players[name] = team
            continue
        for code, members in by_code.items():
            players[conflict_name(name, code)] = members
        logger.warning(
            "The submissions with the NAME %r have different code (the files "
            "that differ: %s), so they are separate players: %s",
            name,
            ", ".join(differences({s: fingerprints[s] for s in team})),
            "; ".join(
                f"{', '.join(members)} as {conflict_name(name, code)!r}"
                for code, members in by_code.items()
            ),
        )
    return players


def conflict_name(name: str, code: str) -> str:
    """Returns the NAME of a player that clashes with others, from its code."""
    return f"{name} (conflict_{tag(code)})"


def qualify(
    directories: Directories,
    qualifier: str,
    options: Options,
    jobs: int | None = None,
    everyone: bool = False,
    explain: bool = False,
) -> Qualification:
    """Plays each player against the qualifier on the first deals.

    The submissions and the deals are in `directories`; the qualifier is
    the only submission whose player has the NAME `qualifier`. The options
    of the games are `options`, with those of each deal, but for the rounds:
    one on each deal.

    The players are known by their NAMEs: the submissions with the same
    NAME and the same code, those of a team, are one player; those with the
    same NAME but different code are renamed (see `group_by_name`). A player
    takes part in the competition if its total score is higher than the
    qualifier's. As in the competition, a player that forfeits on two deals
    is out: it plays no more deals, and it can't take part, whatever its
    score. With `everyone`, all the players that can be loaded take
    part, the qualifier included, which then also plays against itself.
    Prints who can run and who can't, and, with `explain`, why; then it
    writes `submissions.json`, in the directory of the deals, with the
    players and their submissions, the signature of each submission, and
    the competitors, for `play` and `rank`.

    The qualifying matches are saved in the directories of their deals, as
    those of the competition, and played only once (see `play_matches`):
    another run plays only the players that are new, or whose code changed.
    The previous `submissions.json`, if any, is kept, renamed with the date
    and time (see `back_up_qualification`).
    """

    submissions_dir, deals_dir = directories.submissions, directories.deals
    # What may be wrong, before anything is written
    if not submissions_dir.is_dir():
        raise FileNotFoundError(
            f"No directory {submissions_dir}: set the directory of the "
            "submissions in sweepstone.json, or give it to qualify"
        )
    if not has_deals(deals_dir):
        raise FileNotFoundError(
            f"No deals in {deals_dir}: run prepare-deal first, at least "
            f"{QUALIFYING_DEALS} times, for the deals of the qualification"
        )
    deal_dirs = find_deals(deals_dir)[:QUALIFYING_DEALS]
    if len(deal_dirs) < QUALIFYING_DEALS:
        logger.warning(
            "Only %d deals: the qualification should use %d",
            len(deal_dirs),
            QUALIFYING_DEALS,
        )
    # The submissions are loaded with the options of the first deal
    first_options = load_deal(deal_dirs[0], options)
    jobs = jobs or max_parallel_matches(first_options)
    problems, ignored = dict(), dict()
    submissions = find_submissions(
        submissions_dir, first_options, jobs, problems, ignored
    )
    qualifier_id = _find_qualifier(submissions, qualifier, submissions_dir, problems)
    # The qualifier plays against the others
    qualifier_path = submissions.pop(qualifier_id).path
    if not submissions and not problems:
        logger.warning(
            "No submissions in %s, other than the player to beat: each "
            "submission is a directory with a %s",
            submissions_dir,
            PLAYER_FILE,
        )

    rejected = {s: f"can't be loaded: {problem}" for s, problem in problems.items()}
    # The code of all the submissions, even those that can't be loaded
    fingerprints = {
        path.parent.name: fingerprint(path.parent)
        for path in sorted(submissions_dir.glob(f"*/{PLAYER_FILE}"))
        if not _is_ignored(path.parent)
    }
    teams = group_by_name(submissions, fingerprints, rejected)
    paths = {name: submissions[team[0]].path for name, team in teams.items()}
    paths[qualifier] = qualifier_path
    signatures = {s: signature(f) for s, f in sorted(fingerprints.items())}
    # By NAME, as in submissions.json: the submissions of a team are the same
    # code; the matches are found by these signatures only
    by_name = {name: signatures[team[0]] for name, team in teams.items()}
    by_name[qualifier] = signatures[qualifier_id]

    back_up_qualification(deals_dir)
    # One round on each deal
    pairs = [(name, qualifier) for name in teams]
    if everyone:
        # The qualifier competes too, so it plays against itself: a copy of
        # it, under another NAME, to tell its two sides apart in the totals
        copy = f"{qualifier} (copy)"
        paths[copy] = qualifier_path
        by_name[copy] = by_name[qualifier]
        pairs.append((copy, qualifier))
    results = Results()
    # The deals each player forfeited on, with why, one reason for each game
    forfeits: dict[str, dict[str, list[str]]] = defaultdict(dict)
    for deal_dir in deal_dirs:
        # As in the competition, a player that forfeited on two deals is out:
        # it plays no more
        playing = [p for p in pairs if len(forfeits[p[0]]) < MAX_FORFEITS]
        for result in play_matches(
            playing, [deal_dir], paths, options, jobs, signatures=by_name, rounds=1
        ):
            results.add(result)
            # The other player: the qualifier's copy, in the match against it
            [name] = set(result["players"]) - {qualifier} or {qualifier}
            for game in result["games"]:
                if name in game["forfeited"]:
                    reasons = forfeits[name].setdefault(result["deal"], list())
                    if reason := game.get("reasons", dict()).get(name):
                        reasons.append(reason)

    deals = [d.name for d in deal_dirs]
    scores = qualifying_totals(results.games, qualifier, deals)
    if everyone:
        scores[qualifier] = scores.pop(copy)
        forfeits[qualifier] = forfeits.pop(copy)
    competitors = [qualifier] if everyone else list()
    excluded = dict()
    for name in sorted(teams):
        total, other = scores[name]
        out = len(forfeits[name]) >= MAX_FORFEITS
        if everyone or (total > other and not out):
            competitors.append(name)
        elif total > other:
            excluded[name] = f"forfeited on {MAX_FORFEITS} deals"
        else:
            excluded[name] = f"does not beat {qualifier} ({total} - {other})"
    players = teams | {qualifier: [qualifier_id]}
    qualification = Qualification(
        qualifier=qualifier,
        submissions=str(submissions_dir),
        deals=deals,
        players=dict(sorted(players.items())),
        signatures=signatures,
        competitors=sorted(competitors),
        excluded=excluded,
        rejected=dict(sorted(rejected.items())),
        qualification=dict(sorted(scores.items())),
    )
    qualification.save(deals_dir)
    show_qualification(qualification, explain, ignored, forfeits)
    return qualification


def _find_qualifier(
    submissions: dict[str, Submission],
    qualifier: str,
    directory: Path,
    problems: dict[str, str],
) -> str:
    """Returns the id of the qualifier: the only submission with its NAME."""

    found = sorted(s for s, found in submissions.items() if found.name == qualifier)
    if not found:
        unloaded = f" ({len(problems)} can't be loaded)" if problems else ""
        raise ValueError(
            f"No submission in {directory}{unloaded} has the NAME {qualifier!r}, "
            "the player to beat: set qualifier in sweepstone.json to the NAME "
            "of a player, or give it with --qualifier"
        )
    if len(found) > 1:
        raise ValueError(
            f"Several submissions in {directory} have the NAME {qualifier!r}, "
            f"the player to beat: {', '.join(found)}; keep only one, and change "
            "the NAME of the others"
        )
    return found[0]


def back_up_qualification(deals_dir: Path) -> None:
    """Renames the last `submissions.json` with the date and time, if any.

    For example, it becomes `submissions-20261208-131500.json`.
    """

    path = deals_dir / SUBMISSIONS_FILE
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


def show_qualification(
    qualification: Qualification,
    explain: bool = False,
    ignored: dict[str, str] | None = None,
    forfeits: dict[str, dict[str, list[str]]] | None = None,
) -> None:
    """Prints who can run in the competition, and who can't.

    With `explain`, a line for each follows the table, with the reason:
    first the players that can run, then those that can't, by NAME, and the
    submissions that can't be loaded, by the name of their directory. The
    submissions in `ignored`, disabled as their directories start with `_`,
    come last, by the NAME of their player. `forfeits` gives the deals each
    player forfeited on, with why, one reason for each game: how many times
    it forfeited, then, under its line, the reason of each time.
    """

    qualifier = qualification.qualifier
    table = Table(title=f"Qualification against {qualifier}")
    for column in ("Submission", "Player", "Score", qualifier, "Outcome"):
        justify = "right" if column in ("Score", qualifier) else "left"
        table.add_column(column, justify=justify)
    names = {s: name for name, team in qualification.players.items() for s in team}
    for submission in sorted(names.keys() | qualification.rejected.keys()):
        name = names.get(submission, "")
        total, other = qualification.qualification.get(name, ("", ""))
        shown = f"{name} (qualifier)" if name == qualifier else name
        if submission in qualification.rejected or name in qualification.excluded:
            # The reasons only with --explain
            outcome = "[red]can't run[/red]"
        elif name in qualification.competitors:
            outcome = "[green]can run[/green]"
        else:
            # The qualifier, when it does not take part
            continue
        table.add_row(submission, shown, str(total), str(other), outcome)
    console = Console()
    console.print(table)
    if explain:
        for line in _explanations(qualification, ignored or dict(), forfeits or dict()):
            # A line each, however long
            console.print(line, highlight=False, soft_wrap=True)


def show_players(qualification: Qualification) -> None:
    """Prints the players, by NAME, with their ids, submissions, and who qualified.

    The id of a player, a number, stands for its NAME in `play --player`.
    Qualified is a green tick for the competitors, a red cross for the
    others, and for the submissions that can't be loaded. The qualifier is
    marked with `QUALIFIER_MARK`, which a note under the table
    explains.

    The submissions that can't be loaded, and so are no player, come last,
    by the name of their directory, with the NAME in their code, read
    without running it (see `declared_name`), or `UNKNOWN_NAME`.
    """

    table = Table(
        title="Players",
        caption=Text.assemble(QUALIFIER_MARK, " the qualifier"),
        caption_justify="left",
    )
    table.add_column("Id", justify="right")
    for column in ("Player", "Submission"):
        table.add_column(column)
    table.add_column("Qualified", justify="center")
    for id_, name in qualification.player_ids().items():
        qualified = name in qualification.competitors
        # As text, not markup: a NAME may hold brackets
        shown = Text(name)
        if name == qualification.qualifier:
            shown.append_text(QUALIFIER_MARK)
        table.add_row(
            id_,
            shown,
            Text(", ".join(qualification.players[name])),
            QUALIFIED if qualified else NOT_QUALIFIED,
        )
    for submission in sorted(qualification.rejected):
        path = Path(qualification.submissions) / submission / PLAYER_FILE
        name = declared_name(path) or UNKNOWN_NAME
        # No id: it is no player
        table.add_row("", Text(name), Text(submission), NOT_QUALIFIED)
    Console().print(table)


def _explanations(
    qualification: Qualification,
    ignored: dict[str, str],
    forfeits: dict[str, dict[str, list[str]]],
) -> list[Text]:
    """Returns why each player can run, or can't, as `show_qualification` shows."""

    qualifier = qualification.qualifier
    can_run, cannot_run = list(), list()
    for name in sorted(qualification.competitors):
        total, other = qualification.qualification[name]
        if name == qualifier:
            reason = "the player to beat, let in by --all"
        elif total > other:
            reason = f"beats {qualifier} ({total} - {other})"
        else:
            reason = f"let in by --all ({total} - {other})"
        reason += _forfeits(forfeits.get(name, dict()))
        can_run.append(_explanation(name, True, reason))
    for name in sorted(qualification.excluded):
        # The scores, even of the players out for their forfeits
        total, other = qualification.qualification[name]
        beats = "beats" if total > other else "does not beat"
        reason = f"{beats} {qualifier} ({total} - {other})"
        reason += _forfeits(forfeits.get(name, dict()))
        cannot_run.append(_explanation(name, False, reason))
    for submission, reason in sorted(qualification.rejected.items()):
        cannot_run.append(_explanation(submission, False, reason))
    for directory, name in sorted(ignored.items(), key=lambda item: item[1]):
        reason = Text.assemble("the submission ", (directory, "italic"), " is disabled")
        cannot_run.append(_explanation(name, False, reason))
    return can_run + cannot_run


def _forfeits(deals: dict[str, list[str]]) -> str:
    """Returns `; forfeited twice:`, then a reason for each time, or ``.

    `deals` are the deals forfeited on, with why, one reason for each game;
    each reason, that of the first game forfeited on its deal, goes on its
    own line, after a tab.
    """

    if not deals:
        return ""
    times = {1: "once", 2: "twice"}.get(len(deals), f"{len(deals)} times")
    # Saved before the reasons were, if missing
    reasons = [whys[0] for whys in deals.values() if whys]
    return "\n\t".join([f"; forfeited {times}" + ":" * bool(reasons), *reasons])


def _explanation(name: str, can_run: bool, reason: str | Text) -> Text:
    """Returns `name can run: reason`, or `name cannot run: reason`, styled."""

    outcome = ("can run", "green") if can_run else ("cannot run", "red")
    return Text.assemble((name, "italic"), " ", outcome, ": ", reason)
