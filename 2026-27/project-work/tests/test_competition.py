# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Tests the files of the competition: the deals, the qualification, and the
results, and how `play` and `rank` check them.

The matches are written by hand, so no player is run.
"""

import json
import logging
import re
import shutil
from datetime import datetime
from pathlib import Path

import pytest

from sweepstone._competition import play, rank
from sweepstone._deals import find_deals, load_deal, prepare_deal
from sweepstone._info import UNKNOWN_NAME, show_player, show_players
from sweepstone._matches import RESULTS_FILE, play_match, read_results
from sweepstone._options import Options
from sweepstone._qualification import (
    Qualification,
    _unused,
    forced_players,
)
from sweepstone._signature import fingerprint, signature

PLAYERS = Path(__file__).parent / "players"
ALPHA, BETA, GAMMA = "Alpha", "Beta", "Gamma"


@pytest.fixture
def deals(tmp_path: Path) -> Path:
    """Two deals of 10 cards, in `tmp_path/deals`."""
    deals_dir = tmp_path / "deals"
    prepare_deal(Options(num_cards=10, discarded=2, seed=1), 2, deals_dir)
    return deals_dir


def qualify(deals_dir: Path, competitors: list[str], **changes: object) -> None:
    """Writes `submissions.json`, as if `qualify` let `competitors` run."""
    data = {
        "qualifier": "Greedor the Collector",
        "submissions": str(deals_dir.parent / "submissions"),
        "deals": [d.name for d in find_deals(deals_dir)],
        "players": {name: [name.lower()] for name in competitors},
        "signatures": {name.lower(): code_of(name) for name in competitors},
        "competitors": competitors,
        "excluded": {},
        "rejected": {},
        "qualification": {name: (1, 0) for name in competitors},
    }
    data |= changes
    # The ids, by NAME, as qualify gives them
    data.setdefault("ids", {n: i for i, n in enumerate(sorted(data["players"]), 1)})
    Qualification(**data).save(deals_dir)


def headings(text: str) -> list[str]:
    """Returns the headings of the first table in `text`, as rich draws it.

    A heading may take more lines, wrapped: they are joined.
    """

    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("┃"))
    end = next(i for i, line in enumerate(lines) if line.startswith("┡"))
    cells = [line.split("┃")[1:-1] for line in lines[start:end]]
    return [" ".join(" ".join(column).split()) for column in zip(*cells)]


def code_of(name: str) -> str:
    """Returns the signature of the code of the test player `name`."""
    return f"code of {name}"


def codes(*names: str) -> dict[str, str]:
    """Returns the signatures of the code of the test players, by NAME."""
    return {name: code_of(name) for name in names}


def write_match(
    deals_dir: Path,
    deal: str,
    pair: tuple[str, str],
    scores: tuple[int, int],
    forfeited: tuple[str, ...] = (),
    played: datetime = datetime(2026, 12, 9, 15, 30),
    reasons: dict[str, str] | None = None,
) -> None:
    """Adds a match of one round to the `results.json` of a deal, as `play` would.

    The match is known by the signatures of its players (see `code_of`),
    and its games by side, in the order of the signatures.
    """

    sides = sorted(pair, key=code_of)
    by_side = [scores[pair.index(name)] for name in sides]
    games = [
        {
            "round": 0,
            "first": first,
            "scores": by_side,
            "forfeited": sorted(sides.index(name) for name in forfeited),
            "reasons": [(reasons or dict()).get(name) for name in sides],
            "history": [],
        }
        for first in (0, 1)
    ]
    times = {"count": 0, "total": 0.0, "max": 0.0}
    record = {
        "signatures": [code_of(name) for name in sides],
        "played": played.astimezone().isoformat(),
        "games": games,
        "move_times": [times, times],
    }
    path = deals_dir / deal / RESULTS_FILE
    data = json.loads(path.read_text("utf-8")) if path.exists() else {"matches": []}
    data["matches"].append(record)
    path.write_text(json.dumps(data), encoding="utf-8")


# The deals


def test_find_deals_needs_the_directory(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="No directory"):
        find_deals(tmp_path / "deals")


def test_find_deals_needs_a_deal(tmp_path: Path) -> None:
    # Directories without a deal.json, or not named by a number, are no deals
    (tmp_path / "000").mkdir()
    (tmp_path / "extra").mkdir()
    (tmp_path / "extra" / "deal.json").write_text("{}", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="No deals"):
        find_deals(tmp_path)


def test_deals_must_be_a_directory(tmp_path: Path) -> None:
    path = tmp_path / "deals"
    path.write_text("", encoding="utf-8")
    with pytest.raises(NotADirectoryError):
        find_deals(path)
    with pytest.raises(NotADirectoryError):
        prepare_deal(Options(num_cards=10, discarded=2), 1, path)


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"rounds": 2},
        {"deal": None, "seed": 1},
        {"deal": None, "limits": {"memory": 1}},
    ],
)
def test_invalid_deal_files_are_rejected(deals: Path, data: object) -> None:
    deal_dir = deals / "000"
    if isinstance(data, dict) and "deal" in data:
        data["deal"] = load_deal(deal_dir, Options()).deal.to_dict()
    (deal_dir / "deal.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid .*deal.json"):
        load_deal(deal_dir, Options())


def test_deal_overrides_only_what_it_holds(deals: Path) -> None:
    base = Options(rounds=4, debug=True, memory_limit=2.0, seed=9)
    options = load_deal(deals / "000", base)
    assert options.deal is not None
    assert (options.rounds, options.debug, options.memory_limit) == (4, True, 2.0)


def test_match_needs_a_deal() -> None:
    paths = (PLAYERS / "smallest.py", PLAYERS / "smallest.py")
    with pytest.raises(ValueError, match="No deal"):
        play_match((ALPHA, BETA), paths, Options(), "000")


# The results


@pytest.mark.parametrize("key", ["signatures", "games", "played", "move_times"])
def test_invalid_results_are_reported(deals: Path, key: str) -> None:
    write_match(deals, "000", (ALPHA, BETA), (1, 1))
    path = deals / "000" / RESULTS_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["matches"][0][key]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid results in .*: delete the file"):
        read_results(deals, Options(), codes(ALPHA, BETA))


def test_results_say_when_they_were_played(deals: Path) -> None:
    when = datetime(2026, 12, 2, 10, 0)
    write_match(deals, "000", (ALPHA, BETA), (1, 1), played=when)
    [played] = read_results(deals, Options(), codes(ALPHA, BETA)).played.values()
    assert played == when.astimezone()


def test_results_that_are_not_json_are_reported(deals: Path) -> None:
    path = deals / "000" / RESULTS_FILE
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match=RESULTS_FILE):
        read_results(deals, Options(), codes(ALPHA, BETA))


def test_results_are_found_by_the_code_not_the_name(deals: Path) -> None:
    write_match(deals, "000", (ALPHA, BETA), (5, 1))
    write_match(deals, "001", (ALPHA, BETA), (5, 1))
    # The same code as Beta, under another NAME, such as after a conflict:
    # its games are those of Beta
    renamed = f"{BETA} (conflict_0x47A30E10)"
    qualify(
        deals,
        [ALPHA, renamed],
        signatures={"alpha": code_of(ALPHA), renamed.lower(): code_of(BETA)},
    )
    assert rank(deals, Options()).points == {ALPHA: 20, renamed: 4}
    # Another code, under the NAME of Beta: no games yet
    qualify(deals, [ALPHA, BETA], signatures={"alpha": code_of(ALPHA), "beta": "new"})
    with pytest.raises(FileNotFoundError, match="run play first"):
        rank(deals, Options())


def test_rank_needs_the_qualification(deals: Path) -> None:
    with pytest.raises(FileNotFoundError, match="run qualify first"):
        rank(deals, Options())


def test_rank_needs_competitors(deals: Path) -> None:
    qualify(deals, [])
    with pytest.raises(ValueError, match="No competitors"):
        rank(deals, Options())


def test_rank_needs_results(deals: Path) -> None:
    qualify(deals, [ALPHA, BETA])
    # The results of a player that is not a competitor don't count
    write_match(deals, "000", (ALPHA, GAMMA), (5, 0))
    with pytest.raises(FileNotFoundError, match="run play first"):
        rank(deals, Options())


def test_rank_counts_only_the_matches_with_all_their_rounds(deals: Path) -> None:
    qualify(deals, [ALPHA, BETA])
    # One round each, as a qualifying match would have
    for deal in ("000", "001"):
        write_match(deals, deal, (ALPHA, BETA), (5, 1))
    assert rank(deals, Options()).points == {ALPHA: 20, BETA: 4}
    # With two rounds, they lack one: as if not played yet
    with pytest.raises(FileNotFoundError, match="run play first"):
        rank(deals, Options(rounds=2))


def test_rank_warns_of_the_matches_not_played(
    deals: Path, caplog: pytest.LogCaptureFixture
) -> None:
    qualify(deals, [ALPHA, BETA])
    write_match(deals, "000", (ALPHA, BETA), (5, 1))
    with caplog.at_level(logging.WARNING, logger="sweepstone"):
        ranking = rank(deals, Options())
    assert "1 of the 2 matches are not played yet" in caplog.text
    assert ranking.points[ALPHA] > ranking.points[BETA]


def test_ranking_has_the_day_of_the_last_result(
    deals: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Wide enough for the headings not to be cut
    monkeypatch.setenv("COLUMNS", "200")
    qualify(deals, [ALPHA, BETA])
    days = {
        # The last result of the competitors
        ("000", (ALPHA, BETA)): datetime(2026, 12, 2, 23, 59),
        ("001", (ALPHA, BETA)): datetime(2026, 11, 30, 10, 0),
        # Later, but of a player that is not a competitor
        ("001", (ALPHA, GAMMA)): datetime(2027, 1, 1, 12, 0),
    }
    for (deal, pair), day in days.items():
        write_match(deals, deal, pair, (2, 1), played=day)
    rank(deals, Options())
    text = capsys.readouterr().out
    assert "Sweepstone Competition on Wednesday, December 2 2026" in text
    # Only the id, the player, and its points
    assert headings(text) == ["ID", "Player", "Points"]
    # By points: Alpha, id 1, first
    rows = [line for line in text.splitlines() if line.startswith("│")]
    assert [cell.strip() for cell in rows[0].split("│")[1:3]] == ["1", ALPHA]


def test_rank_draws_bars(deals: Path, capsys: pytest.CaptureFixture[str]) -> None:
    qualify(deals, [ALPHA, BETA])
    write_match(deals, "000", (ALPHA, BETA), (12_345, 4_000))
    write_match(deals, "001", (ALPHA, BETA), (0, 0))
    rank(deals, Options(), bar=True)
    shown = capsys.readouterr().out
    assert "Sweepstone Competition on" in shown
    # Only the players, with their ids, their points and their bars
    assert headings(shown) == ["ID", "Player", "Points", ""]
    bars = {}
    # Two games for each match, one each player starts
    for line in shown.splitlines():
        for player, points in ((ALPHA, "24,690"), (BETA, "8,000")):
            if player in line:
                assert points in line
                bars[player] = line.count("█")
    # The first fills the width; the others, in proportion
    assert bars[ALPHA] > 0
    assert abs(bars[BETA] - bars[ALPHA] * 4_000 / 12_345) <= 1


def test_rank_warns_of_the_removed_players_and_deals(
    deals: Path, caplog: pytest.LogCaptureFixture
) -> None:
    qualify(deals, [ALPHA, BETA, GAMMA])
    for deal in ("000", "001"):
        write_match(deals, deal, (ALPHA, BETA), (3, 1))
        write_match(deals, deal, (BETA, GAMMA), (3, 1))
    write_match(deals, "000", (ALPHA, GAMMA), (3, 1))
    write_match(deals, "001", (ALPHA, GAMMA), (0, 1), forfeited=(ALPHA,))
    with caplog.at_level(logging.INFO, logger="sweepstone"):
        ranking = rank(deals, Options())
    # The outcome of the rules, not a problem: no warning
    [record] = [r for r in caplog.records if "removed from the pool" in r.message]
    assert record.levelno == logging.INFO
    # By number, not by the name of its directory
    assert record.message == "Deals removed from the pool: 1"
    assert ranking.void_deals == {"001"}


def test_rank_shows_the_points_of_a_player_on_each_deal(
    deals: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Wide enough for the notes not to wrap
    monkeypatch.setenv("COLUMNS", "200")
    qualify(deals, [ALPHA, BETA, GAMMA])
    for deal in ("000", "001"):
        write_match(deals, deal, (ALPHA, BETA), (3, 1))
        write_match(deals, deal, (BETA, GAMMA), (3, 1))
    write_match(deals, "000", (ALPHA, GAMMA), (3, 1))
    # Alpha forfeits on 001, which is removed from the pool
    write_match(deals, "001", (ALPHA, GAMMA), (0, 1), forfeited=(ALPHA,))

    def cells(text: str) -> list[list[str]]:
        rows = [line for line in text.splitlines() if line.startswith("│")]
        return [[cell.strip() for cell in row.split("│")[1:-1]] for row in rows]

    # By its id: Beta is the second NAME
    ranking = rank(deals, Options(), players=["2"])
    text = capsys.readouterr().out
    assert f"{BETA} in the Sweepstone Competition on" in text
    assert headings(text) == ["Deal", "Games", "Points", "Opponents"]
    # Two games against each other player on each deal: 1 + 1 against
    # Alpha's 3 + 3, and 3 + 3 against Gamma's 1 + 1; none on 001
    assert cells(text) == [
        ["0", "4", "8", "8"],
        ["1", "0", "0", "0"],
        ["Total", "4", "8", "8"],
    ]
    assert "Removed from the pool: deals 1" in text
    assert ranking.points[BETA] == 8
    # Against one opponent only
    rank(deals, Options(), players=[BETA, GAMMA])
    text = capsys.readouterr().out
    assert f"{BETA} against {GAMMA} in the Sweepstone Competition on" in text
    # The points of the opponent under its NAME
    assert headings(text) == ["Deal", "Games", "Points", GAMMA]
    assert cells(text) == [
        ["0", "2", "6", "2"],
        ["1", "0", "0", "0"],
        ["Total", "2", "6", "2"],
    ]
    # A player removed: none of its games count
    write_match(deals, "000", (ALPHA, GAMMA), (0, 1), forfeited=(ALPHA,))
    rank(deals, Options(), players=[ALPHA])
    assert f"{ALPHA} is removed: it forfeited on deals 0, 1" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("players", "error"),
    [
        (["Nobody"], "Not a valid id, player name, or submission: 'Nobody'"),
        ([ALPHA, "1"], "given twice: a player never plays against itself"),
        ([ALPHA, BETA, GAMMA], "3 players given"),
    ],
)
def test_rank_shows_one_or_two_competitors(
    deals: Path, players: list[str], error: str
) -> None:
    qualify(deals, [ALPHA, BETA, GAMMA])
    write_match(deals, "000", (ALPHA, BETA), (3, 1))
    with pytest.raises(ValueError, match=error):
        rank(deals, Options(), players=players)


def test_rank_only_on_some_deals(
    deals: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    qualify(deals, [ALPHA, BETA])
    write_match(deals, "000", (ALPHA, BETA), (3, 1))
    write_match(deals, "001", (ALPHA, BETA), (0, 1), forfeited=(ALPHA,))
    # On 000 only, as if the pool were only that deal: no forfeit
    with caplog.at_level(logging.WARNING, logger="sweepstone"):
        ranking = rank(deals, Options(), deals=["0"])
    assert ranking.points == {ALPHA: 6, BETA: 2}
    assert not ranking.void_deals
    # The matches on the other deals are not missing
    assert "not played yet" not in caplog.text
    assert "Only on deals 0" in capsys.readouterr().out
    # On both, given at once or one by one: 001 is removed from the pool
    for chosen in (["0,1"], ["001", "0"]):
        ranking = rank(deals, Options(), deals=chosen)
        assert ranking.void_deals == {"001"}
        assert "Only on deals 0, 1" in capsys.readouterr().out
    # Without, no note
    rank(deals, Options())
    assert "Only on deals" not in capsys.readouterr().out
    with pytest.raises(ValueError, match="No deal '2'"):
        rank(deals, Options(), deals=["0,2"])


# The qualification


def test_unused_name() -> None:
    taken = Path("submissions.json")
    assert _unused(taken) == taken
    # As if the backups of the same second were already there
    assert _unused(Path(__file__)).name == "test_competition-1.py"


def test_play_stops_if_a_competitor_is_gone(deals: Path) -> None:
    qualify(deals, [ALPHA, BETA])
    with pytest.raises(FileNotFoundError, match="alpha"):
        play(deals, Options(), jobs=1)


def test_play_stops_if_the_code_changed(deals: Path) -> None:
    submissions = deals.parent / "submissions"
    code = dict()
    for name in (ALPHA, BETA):
        (submissions / name.lower()).mkdir(parents=True)
        shutil.copy(PLAYERS / "smallest.py", submissions / name.lower() / "player.py")
        code[name.lower()] = signature(fingerprint(submissions / name.lower()))
    qualify(deals, [ALPHA, BETA], signatures=code)
    (submissions / "beta" / "helper.py").write_text("X = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="beta"):
        play(deals, Options(), jobs=1)


def test_play_warns_without_two_competitors(
    deals: Path, caplog: pytest.LogCaptureFixture
) -> None:
    submissions = deals.parent / "submissions"
    (submissions / "alpha").mkdir(parents=True)
    shutil.copy(PLAYERS / "smallest.py", submissions / "alpha" / "player.py")
    code = {"alpha": signature(fingerprint(submissions / "alpha"))}
    qualify(deals, [ALPHA], signatures=code)
    with caplog.at_level(logging.WARNING, logger="sweepstone"):
        play(deals, Options(), jobs=1)
    assert "1 competitors: no match to play" in caplog.text
    assert not list(deals.glob(f"*/{RESULTS_FILE}"))


def test_players_are_listed(deals: Path, capsys: pytest.CaptureFixture[str]) -> None:
    qualify(
        deals,
        [ALPHA],
        players={ALPHA: ["alpha", "alpha2"], BETA: ["beta"], "[Greedor]": ["sq"]},
        qualifier="[Greedor]",
        excluded={BETA: "does not beat [Greedor] (0 - 1)"},
        rejected={
            "delta": "can't be loaded: no Player",
            "epsilon": "can't be loaded: no NAME",
        },
    )
    # The NAME of a submission that can't be loaded is read from its code
    (deals.parent / "submissions/delta").mkdir(parents=True)
    shutil.copy(PLAYERS / "no_super.py", deals.parent / "submissions/delta/player.py")
    show_players(Qualification.load(deals))
    text = capsys.readouterr().out
    assert headings(text) == ["ID", "Player", "Submission", "Qualified"]
    rows = [line for line in text.splitlines() if "│" in line]
    cells = [[cell.strip() for cell in row.split("│")[1:-1]] for row in rows]
    # The rows, under the heading, each player with its id, by NAME
    assert cells == [
        ["1", ALPHA, "alpha, alpha2", "✔"],
        ["2", BETA, "beta", "✘"],
        # Brackets in a NAME are text, not markup; the qualifier is marked
        ["3", "[Greedor]*", "sq", "✘"],
        # No player, no id
        ["", "No Super", "delta", "✘"],
        # Or unknown
        ["", UNKNOWN_NAME, "epsilon", "✘"],
    ]
    # The mark is explained under the table
    assert "* the qualifier" in text
    # The same, when the qualifier competes, but for its outcome
    qualification = Qualification.load(deals)
    qualification.competitors.append("[Greedor]")
    show_players(qualification)
    rows = [line for line in capsys.readouterr().out.splitlines() if "│" in line]
    assert [cell.strip() for cell in rows[2].split("│")[1:-1]] == [
        "3",
        "[Greedor]*",
        "sq",
        "✔",
    ]


def test_players_forced_in_and_out(deals: Path) -> None:
    qualify(
        deals,
        [ALPHA],
        players={ALPHA: ["alpha"], BETA: ["beta"], GAMMA: ["gamma"], "Q": ["q"]},
        qualifier="Q",
        rejected={"delta": "can't be loaded: no Player"},
    )
    qualification = Qualification.load(deals)
    # By NAME, id (Q is the fourth), or submission
    forced = forced_players(qualification, [BETA, "4"], ["alpha"])
    assert forced == ({BETA, "Q"}, {ALPHA})


@pytest.mark.parametrize(
    ("qualified", "disqualified", "error"),
    [
        (["Nobody"], [], "Not a valid id, player name, or submission: 'Nobody'"),
        # A submission that can't be loaded is no player, by any name
        (["delta"], [], "Not a valid id, player name, or submission: 'delta'"),
        (["No Super"], [], "Not a valid id, player name, or submission: 'No Super'"),
        ([ALPHA], ["1"], "Both qualified and disqualified: Alpha"),
    ],
)
def test_players_forced_must_be_players(
    deals: Path, qualified: list[str], disqualified: list[str], error: str
) -> None:
    qualify(deals, [ALPHA], rejected={"delta": "can't be loaded: no Player"})
    (deals.parent / "submissions/delta").mkdir(parents=True)
    shutil.copy(PLAYERS / "no_super.py", deals.parent / "submissions/delta/player.py")
    with pytest.raises(ValueError, match=error):
        forced_players(Qualification.load(deals), qualified, disqualified)


def test_a_player_is_shown_with_its_games(
    deals: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Wide enough for the reasons not to wrap
    monkeypatch.setenv("COLUMNS", "200")
    qualify(
        deals,
        [ALPHA, BETA],
        players={ALPHA: ["alpha"], BETA: ["beta"], GAMMA: ["gamma"]},
        signatures={name.lower(): code_of(name) for name in (ALPHA, BETA, GAMMA)},
        qualifier=GAMMA,
        qualification={ALPHA: (30, 20), BETA: (25, 20)},
        rejected={"delta": "can't be loaded: no Player"},
    )
    write_match(deals, "000", (ALPHA, GAMMA), (15, 10))
    write_match(deals, "000", (ALPHA, BETA), (7, 9))
    why = "play(): 16 is not a card in hand"
    write_match(deals, "001", (ALPHA, BETA), (0, 5), (ALPHA,), reasons={ALPHA: why})
    # By id, NAME, or submission, the same
    for player in ("1", ALPHA, "alpha"):
        show_player(deals, Qualification.load(deals), player)
        text = capsys.readouterr().out
        assert text.startswith(f"1. {ALPHA}, by alpha, qualified: ✔")
        assert f"Qualification 30 - 20 against {GAMMA}" in text
        # Two games on each match, against the qualifier too
        # The deals by number, not by the names of their directories
        rows = [line for line in text.splitlines() if re.match(r"│ +[01] │", line)]
        assert len(rows) == 6
        assert sum(why in row for row in rows) == 2
        # Its score, when it forfeited, is not available
        forfeited = [row for row in rows if why in row]
        for row in forfeited:
            cells = [cell.strip() for cell in row.split("│")[5:8]]
            assert cells == ["na", "5", f"Forfeited: {why}"]
        # Its games, points, deals forfeited, and the times of its moves
        summary = text[text.index("┃ Games") :]
        assert headings(summary) == [
            "Games",
            "Points",
            "Forfeits",
            "Mean move",
            "Max move",
        ]
        [row] = [x for x in summary.splitlines() if x.startswith("│")]
        assert [cell.strip() for cell in row.split("│")[1:4]] == ["6", "44", "1"]
    # The opponent's forfeits are shown too, as such
    show_player(deals, Qualification.load(deals), BETA)
    text = capsys.readouterr().out
    assert headings(text) == [
        "Deal",
        "Opponent",
        "Round",
        "First",
        "Score",
        "Opponent",
        "Notes",
    ]
    [row] = [line for line in text.splitlines() if why in line][:1]
    # The opponent forfeited: its score is not available
    assert [cell.strip() for cell in row.split("│")[5:]] == [
        "5",
        "na",
        f"Opponent forfeited: {why}",
        "",
    ]
    # A player with no games
    for deal in ("000", "001"):
        (deals / deal / RESULTS_FILE).unlink()
    show_player(deals, Qualification.load(deals), GAMMA)
    text = capsys.readouterr().out
    assert text.startswith(f"3. {GAMMA}*, by gamma, qualified: ✘")
    assert "The player to beat" in text
    assert "No games saved yet" in text
    # A submission that can't be loaded
    show_player(deals, Qualification.load(deals), "delta")
    assert "is no player: can't be loaded: no Player" in capsys.readouterr().out
    # By the NAME in its code, as info lists it
    (deals.parent / "submissions/delta").mkdir(parents=True)
    shutil.copy(PLAYERS / "no_super.py", deals.parent / "submissions/delta/player.py")
    show_player(deals, Qualification.load(deals), "No Super")
    text = capsys.readouterr().out
    assert text.startswith("No Super, the submission delta, is no player")
    with pytest.raises(ValueError, match="Not a valid id, player name, or submission"):
        show_player(deals, Qualification.load(deals), "Nobody")


# Playing some matches again


@pytest.fixture
def three_players(deals: Path) -> Path:
    """Alpha, Beta, and Gamma, each with its own code, all competitors."""
    submissions = deals.parent / "submissions"
    code = dict()
    for number, name in enumerate((ALPHA, BETA, GAMMA)):
        directory = submissions / name.lower()
        directory.mkdir(parents=True)
        source = (PLAYERS / "smallest.py").read_text(encoding="utf-8")
        (directory / "player.py").write_text(f"{source}\nX = {number}\n", "utf-8")
        code[name.lower()] = signature(fingerprint(directory))
    qualify(deals, [ALPHA, BETA, GAMMA], signatures=code)
    return deals


def replayed(deals: Path) -> set[tuple[str, frozenset[str]]]:
    """Returns the matches played since `forget_when_played`, by deal and NAMEs.

    The others keep the time `forget_when_played` gave them.
    """

    names = {v: k for k, v in Qualification.load(deals).player_signatures().items()}
    found = set()
    for path in deals.glob(f"*/{RESULTS_FILE}"):
        for match in json.loads(path.read_text("utf-8"))["matches"]:
            if not match["played"].startswith("2000"):
                players = frozenset(names[s] for s in match["signatures"])
                found.add((path.parent.name, players))
    return found


def forget_when_played(deals: Path) -> None:
    """Sets when each saved match was played to a time long ago."""
    for path in deals.glob(f"*/{RESULTS_FILE}"):
        data = json.loads(path.read_text("utf-8"))
        for match in data["matches"]:
            match["played"] = "2000-01-01T00:00:00+00:00"
        path.write_text(json.dumps(data), encoding="utf-8")


def test_player_ids(three_players: Path) -> None:
    qualification = Qualification.load(three_players)
    assert qualification.player_ids() == {"1": ALPHA, "2": BETA, "3": GAMMA}
    assert qualification.player_name("3") == qualification.player_name(GAMMA)
    # Or by submission
    assert qualification.player_name("gamma") == GAMMA
    # A NAME wins over an id
    qualification.players["2"] = qualification.players.pop(ALPHA)
    qualification.ids["2"] = qualification.ids.pop(ALPHA)
    assert qualification.player_ids()["1"] == "2"
    assert qualification.player_name("2") == "2"
    assert qualification.player_name("Nobody") == "Nobody"
    # An id wins over a submission
    qualification.players[GAMMA] = ["1"]
    assert qualification.player_name("1") == "2"


def test_play_some_matches(three_players: Path) -> None:
    deals = three_players
    pairs = {frozenset(p) for p in ((ALPHA, BETA), (ALPHA, GAMMA), (BETA, GAMMA))}
    # Only the matches chosen: those of Alpha on deal 000
    play(deals, Options(), jobs=2, deals=["0"], players=[ALPHA])
    assert replayed(deals) == {("000", p) for p in pairs if ALPHA in p}
    forget_when_played(deals)
    # Then only those not played yet
    play(deals, Options(), jobs=2)
    assert replayed(deals) == {
        (d, p) for d in ("000", "001") for p in pairs if d == "001" or ALPHA not in p
    }
    forget_when_played(deals)
    # Without --force, nothing is played again, even if chosen
    play(deals, Options(), jobs=2)
    play(deals, Options(), jobs=2, deals=["1"], players=[BETA])
    assert replayed(deals) == set()


def test_play_again_some_matches(three_players: Path) -> None:
    deals = three_players
    pairs = {frozenset(p) for p in ((ALPHA, BETA), (ALPHA, GAMMA), (BETA, GAMMA))}
    play(deals, Options(), jobs=2)
    forget_when_played(deals)
    # A deal: all its matches; 1 is 001
    play(deals, Options(), jobs=2, deals=["1"], force=True)
    assert replayed(deals) == {("001", p) for p in pairs}
    forget_when_played(deals)
    # A player: its matches against all the others, on all the deals; by
    # its id, 2, as Beta is the second NAME
    play(deals, Options(), jobs=2, players=["2"], force=True)
    assert replayed(deals) == {
        (d, p) for d in ("000", "001") for p in pairs if BETA in p
    }
    forget_when_played(deals)
    # A player on a deal
    play(deals, Options(), jobs=2, deals=["000"], players=[GAMMA], force=True)
    assert replayed(deals) == {("000", p) for p in pairs if GAMMA in p}
    forget_when_played(deals)
    # Some deals at once, separated by commas: all their matches
    play(deals, Options(), jobs=2, deals=["0,1"], players=[ALPHA, BETA], force=True)
    assert replayed(deals) == {(d, frozenset((ALPHA, BETA))) for d in ("000", "001")}
    forget_when_played(deals)
    # Two players on a deal: only their match
    play(deals, Options(), jobs=2, deals=["001"], players=[ALPHA, GAMMA], force=True)
    assert replayed(deals) == {("001", frozenset((ALPHA, GAMMA)))}
    forget_when_played(deals)
    # Alone, all the matches
    play(deals, Options(), jobs=2, force=True)
    assert replayed(deals) == {(d, p) for d in ("000", "001") for p in pairs}
    # Played again from the first round, so the matches are whole
    rank(deals, Options())


@pytest.mark.parametrize(
    ("choice", "error"),
    [
        ({"deals": ["2"]}, "No deal '2'.*use one of 0, 1$"),
        ({"deals": ["first"]}, "No deal 'first'"),
        ({"players": ["Delta"]}, "Not a valid id, player name, or submission: 'Delta'"),
        ({"players": [ALPHA, BETA, GAMMA]}, "3 players given"),
        ({"players": ["4"]}, "Not a valid id, player name, or submission: '4'"),
        # An id and the NAME of the same player are the same
        ({"players": ["1", ALPHA, "2", "3"]}, "3 players given"),
    ],
)
def test_play_again_needs_deals_and_competitors(
    three_players: Path, choice: dict, error: str
) -> None:
    with pytest.raises(ValueError, match=error):
        play(three_players, Options(), jobs=1, **choice)
    assert not list(three_players.glob(f"*/{RESULTS_FILE}"))


def test_play_tells_a_player_that_does_not_run(three_players: Path) -> None:
    path = three_players / "submissions.json"
    data = json.loads(path.read_text())
    data["competitors"].remove(GAMMA)
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match=f"Not a competitor: '{GAMMA}'"):
        play(three_players, Options(), jobs=1, players=[GAMMA])
    assert not list(three_players.glob(f"*/{RESULTS_FILE}"))
