# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""The qualification: who plays in the competition, and as which player."""

from collections.abc import Iterable
from dataclasses import dataclass, fields
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.table import Table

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
]

QUALIFYING_DEALS = 5
SUBMISSIONS_FILE = "submissions.json"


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

    def competitor_paths(self) -> dict[str, Path]:
        """Returns the `player.py` of each competitor, by NAME."""
        return {
            name: Path(self.submissions) / self.players[name][0] / PLAYER_FILE
            for name in self.competitors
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
) -> dict[str, Submission]:
    """Returns each submission that can be loaded, by id.

    The id of a submission is the name of its directory; the other files in
    the directory are for the player's own use. The submissions that can't
    be loaded are left out, and why goes in `problems`, if given. What a
    submission writes while loaded goes on the screen only with -vv, each line
    after its id.
    """

    paths = sorted(directory.glob(f"*/{PLAYER_FILE}"))
    with Slots(jobs) as slots:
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
    qualifier's; with `everyone`, all the players that can be loaded take
    part, the qualifier included, which then also plays against itself.
    Prints who can run and who can't, and
    writes `submissions.json`, in the directory of the deals, with the
    players and their submissions, the signature of each submission, and
    the competitors, for `play` and `rank`.

    Each run plays all the players again, and keeps no result: only the
    previous `submissions.json`, if any, is kept, renamed with the date and
    time (see `back_up_qualification`).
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
    problems = dict()
    submissions = find_submissions(submissions_dir, first_options, jobs, problems)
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
    }
    teams = group_by_name(submissions, fingerprints, rejected)
    paths = {name: submissions[team[0]].path for name, team in teams.items()}
    paths[qualifier] = qualifier_path

    back_up_qualification(deals_dir)
    # One round on each deal
    pairs = [(name, qualifier) for name in teams]
    if everyone:
        # The qualifier competes too, so it plays against itself, a copy of
        # it under another name, as the results are kept by NAME
        copy = f"{qualifier} (copy)"
        paths[copy] = qualifier_path
        pairs.append((copy, qualifier))
    results = Results()
    played = play_matches(pairs, deal_dirs, paths, options, jobs, rounds=1, save=False)
    for result in played:
        results.add(result)

    deals = [d.name for d in deal_dirs]
    scores = qualifying_totals(results.games, qualifier, deals)
    if everyone:
        scores[qualifier] = scores.pop(copy)
    competitors = [qualifier] if everyone else list()
    excluded = dict()
    for name in sorted(teams):
        total, other = scores[name]
        if total > other or everyone:
            competitors.append(name)
        else:
            excluded[name] = f"does not beat {qualifier} ({total} - {other})"
    players = teams | {qualifier: [qualifier_id]}
    qualification = Qualification(
        qualifier=qualifier,
        submissions=str(submissions_dir),
        deals=deals,
        players=dict(sorted(players.items())),
        signatures={s: signature(f) for s, f in sorted(fingerprints.items())},
        competitors=sorted(competitors),
        excluded=excluded,
        rejected=dict(sorted(rejected.items())),
        qualification=dict(sorted(scores.items())),
    )
    qualification.save(deals_dir)
    show_qualification(qualification)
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


def show_qualification(qualification: Qualification) -> None:
    """Prints who can run in the competition, and who can't."""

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
        if submission in qualification.rejected:
            reason = qualification.rejected[submission]
            outcome = f"[red]can't run[/red]: {reason}"
        elif name in qualification.excluded:
            outcome = f"[red]can't run[/red]: {qualification.excluded[name]}"
        elif name in qualification.competitors:
            outcome = "[green]can run[/green]"
        else:
            # The qualifier, when it does not take part
            continue
        table.add_row(submission, shown, str(total), str(other), outcome)
    Console().print(table)
