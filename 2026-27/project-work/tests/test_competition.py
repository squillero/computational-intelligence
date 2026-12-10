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
import shutil
from datetime import datetime
from pathlib import Path

import pytest

from sweepstone._competition import play, rank
from sweepstone._deals import find_deals, load_deal, prepare_deal
from sweepstone._matches import RESULTS_FILE, play_match, read_results
from sweepstone._options import Options
from sweepstone._qualification import Qualification, _unused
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
    Qualification(**(data | changes)).save(deals_dir)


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
    deals: Path, capsys: pytest.CaptureFixture[str]
) -> None:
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
    assert (
        "Sweepstone Competition on Wednesday, December 2 2026"
        in capsys.readouterr().out
    )


def test_rank_draws_bars(deals: Path, capsys: pytest.CaptureFixture[str]) -> None:
    qualify(deals, [ALPHA, BETA])
    write_match(deals, "000", (ALPHA, BETA), (12_345, 4_000))
    write_match(deals, "001", (ALPHA, BETA), (0, 0))
    rank(deals, Options(), bar=True)
    shown = capsys.readouterr().out
    assert "Sweepstone Competition on" in shown
    # Only the players, their points and their bars
    assert "Mean move" not in shown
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
    with caplog.at_level(logging.WARNING, logger="sweepstone"):
        ranking = rank(deals, Options())
    assert "Deals removed from the pool: 001" in caplog.text
    assert ranking.void_deals == {"001"}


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
