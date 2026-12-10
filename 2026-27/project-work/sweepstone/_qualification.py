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
    "forced_players",
    "group_by_name",
    "qualify",
    "qualifying_totals",
]

QUALIFYING_DEALS = 5
# A player that forfeits on this many deals is out, as in the competition
MAX_FORFEITS = 2
SUBMISSIONS_FILE = "submissions.json"
# Whether a player is qualified, in the tables of qualify and info
QUALIFIED, NOT_QUALIFIED = "[green]✔[/green]", "[red]✘[/red]"
# Why a player disqualified with `qualify --force-disqualify` can't run
DISQUALIFIED = "disqualified by hand"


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
    # The id of each player, a number, 1, 2, ..., by NAME
    ids: dict[str, int]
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
        """Returns the NAME of each player, by its id, as text, in order."""
        order = sorted(self.ids.items(), key=lambda item: item[1])
        return {str(id_): name for name, id_ in order}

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

    def rejected_submissions(self, player: str) -> list[str]:
        """Returns the submissions that can't be loaded that `player` names.

        `player` is the name of their directory, or the NAME in their code,
        read without running it (see `declared_name`), as `info` lists them;
        none if it is neither.
        """

        if player in self.rejected:
            return [player]
        return [
            submission
            for submission in sorted(self.rejected)
            if declared_name(Path(self.submissions) / submission / PLAYER_FILE)
            == player
        ]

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
) -> dict[str, Submission]:
    """Returns each submission that can be loaded, by id.

    The id of a submission is the name of its directory; the other files in
    the directory are for the player's own use. A directory whose name starts
    with `_` is not a submission: it is ignored, and said so with -v. The
    submissions that can't be loaded are left out, and why goes in
    `problems`, if given. What a submission writes while loaded goes on the
    screen only with -vv, under its id.
    """

    paths = []
    for path in sorted(directory.glob(f"*/{PLAYER_FILE}")):
        if _is_ignored(path.parent):
            logger.info("Ignoring %s: its name starts with '_'", path.parent)
        else:
            paths.append(path)
    with Slots(jobs) as slots:
        loaded = slots.map(lambda slot, path: _load(path, options, slot), paths)
    submissions = dict()
    for path, (name, problem) in zip(paths, loaded):
        if problem is None:
            submissions[path.parent.name] = Submission(path, name)
        else:
            # The reason is in submissions.json, and in info --player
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
    force_qualify: Iterable[str] = (),
    force_disqualify: Iterable[str] = (),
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
    is out: it plays all its games, but it can't take part, whatever its
    score. With `everyone`, all the players that can be loaded take
    part, the qualifier included, which then also plays against itself.
    It writes `submissions.json`, in the directory of the deals, with the
    players and their submissions, the signature of each submission, and
    the competitors, for `play` and `rank`, and returns it, to print (see
    `show_qualification`).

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
    players = dict(sorted((teams | {qualifier: [qualifier_id]}).items()))
    ids = {name: id_ for id_, name in enumerate(players, 1)}
    # The players forced in or out, checked before any game is played
    known = Qualification(
        qualifier=qualifier,
        submissions=str(submissions_dir),
        deals=list(),
        players=players,
        ids=ids,
        signatures=signatures,
        competitors=list(),
        excluded=dict(),
        rejected=rejected,
        qualification=dict(),
    )
    forced_in, forced_out = forced_players(known, force_qualify, force_disqualify)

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
    # The deals each player forfeited on: all its games are played anyway
    forfeits: dict[str, set[str]] = defaultdict(set)
    for result in play_matches(
        pairs, deal_dirs, paths, options, jobs, signatures=by_name, rounds=1
    ):
        results.add(result)
        # The other player: the qualifier's copy, in the match against it
        [name] = set(result["players"]) - {qualifier} or {qualifier}
        if any(name in game["forfeited"] for game in result["games"]):
            forfeits[name].add(result["deal"])

    deals = [d.name for d in deal_dirs]
    scores = qualifying_totals(results.games, qualifier, deals)
    if everyone:
        scores[qualifier] = scores.pop(copy)
        forfeits[qualifier] = forfeits.pop(copy, set())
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
    # By hand, whatever the scores
    for name in sorted(forced_in):
        competitors.append(name)
        excluded.pop(name, None)
        logger.info("Qualified %s by hand", name)
    for name in sorted(forced_out):
        competitors = [c for c in competitors if c != name]
        # The qualifier is not a competitor, unless let in: nothing to say
        if name != qualifier:
            excluded[name] = DISQUALIFIED
        logger.info("Disqualified %s by hand", name)
    qualification = Qualification(
        ids=ids,
        qualifier=qualifier,
        submissions=str(submissions_dir),
        deals=deals,
        players=players,
        signatures=signatures,
        competitors=sorted(set(competitors)),
        excluded=dict(sorted(excluded.items())),
        rejected=dict(sorted(rejected.items())),
        qualification=dict(sorted(scores.items())),
    )
    qualification.save(deals_dir)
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


def forced_players(
    qualification: Qualification,
    qualified: Iterable[str] = (),
    disqualified: Iterable[str] = (),
) -> tuple[set[str], set[str]]:
    """Returns the NAMEs of the players forced in, and of those forced out.

    The players are given by NAME, id, or submission (see `player_name`),
    as `qualify --force-qualify` and `--force-disqualify` take them; only
    `players`, `ids`, and `rejected` of `qualification` are used.

    Raises
    ------
    ValueError
        If a player is unknown, or both qualified and disqualified.
    """

    names = list()
    for chosen in (qualified, disqualified):
        names.append(set())
        for player in chosen:
            name = qualification.player_name(player)
            if name not in qualification.players:
                raise ValueError(not_a_player(player))
            names[-1].add(name)
    forced_in, forced_out = names
    if both := forced_in & forced_out:
        raise ValueError(
            f"Both qualified and disqualified: {', '.join(sorted(both))}; choose one"
        )
    return forced_in, forced_out


def not_a_player(player: str) -> str:
    """Returns the error for `player`, which is no player, as `info` lists them."""
    return f"Not a valid id, player, or submission: {player!r}"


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
