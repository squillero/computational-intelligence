# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Tests the tournament: the command line, the steps, and the ranking."""

import json
import shutil
from dataclasses import fields
from pathlib import Path

import pytest
import typer
import typer.main
from typer.testing import CliRunner

import tournament
from sweepstone._options import Deal, Options, Timeouts
from tournament import (
    GameResult,
    Qualification,
    compute_ranking,
    find_deals,
    prepare_deal,
    qualifying_totals,
    read_options,
)

DEAL = {"player1": [1, 4, 6, 9], "player2": [2, 3, 7, 10], "unused": [5, 8]}
OTHER_DEAL = {"player1": [1, 3, 5], "player2": [2, 4, 6], "unused": [7, 8]}
PROJECT = Path(__file__).parent.parent


@pytest.fixture(autouse=True)
def in_tmp_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Runs each test in an empty directory, without a `sweepstone.json`."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


def write_json(path: str | Path, data: object) -> None:
    Path(path).write_text(json.dumps(data), encoding="utf-8")


PREPARE_DEAL = typer.main.get_command(tournament.app).commands["prepare-deal"]


def parse_prepare_deal(*argv: str) -> dict[str, object]:
    """The options of `prepare-deal`, as the command gets them."""
    return PREPARE_DEAL.make_context("prepare-deal", list(argv)).params


def options_from(*argv: str) -> Options:
    params = parse_prepare_deal(*argv)
    del params["num_deals"]
    return read_options(params.pop("options_file"), **params)


def run(*argv: str) -> int:
    """Runs `tournament.py` with the arguments `argv`; returns the exit code."""
    result = CliRunner().invoke(tournament.app, list(argv))
    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    return result.exit_code


# The options of the command line


def test_every_option_has_a_flag() -> None:
    flags = {flag for param in PREPARE_DEAL.params for flag in param.opts}
    names = [f.name for f in fields(Options) if f.name != "timeouts"]
    names += [f"timeout_{f.name}" for f in fields(Timeouts)]
    for name in names:
        assert f"--{name.replace('_', '-')}" in flags


def test_num_deals_and_rounds() -> None:
    assert parse_prepare_deal()["num_deals"] == 5
    assert parse_prepare_deal("-n", "3")["num_deals"] == 3
    assert options_from().rounds == 1
    assert options_from("-r", "3").rounds == 3
    for option in ("-n", "-r"):
        with pytest.raises(typer.BadParameter):
            parse_prepare_deal(option, "0")


def test_no_options_file_gives_defaults() -> None:
    assert options_from() == Options()


def test_sweepstone_json_is_read_by_default() -> None:
    write_json("sweepstone.json", {"num_cards": 20, "seed": 3})
    assert options_from() == Options(num_cards=20, seed=3)


def test_other_options_file() -> None:
    write_json("sweepstone.json", {"num_cards": 20})
    write_json("other.json", {"debug": True})
    # The other file replaces sweepstone.json
    assert options_from("-o", "other.json") == Options(debug=True)


def test_missing_options_file_is_an_error() -> None:
    with pytest.raises(FileNotFoundError):
        options_from("-o", "missing.json")


def test_overrides() -> None:
    write_json(
        "sweepstone.json",
        {"num_cards": 20, "timeouts": {"play": 1}, "cpus": 2, "debug": True},
    )
    options = options_from(
        "--discarded=4",
        "--timeout-load=60",
        "--memory-limit=none",
        "--cpus=4",
        "--no-debug",
    )
    assert options == Options(
        num_cards=20,
        discarded=4,
        timeouts=Timeouts(load=60, play=1),
        memory_limit=None,
        cpus=4,
        debug=False,
    )


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["--num-cards", "12"], Options(num_cards=12)),
        (["--discarded", "0"], Options(discarded=0)),
        (
            ["--num-cards", "50", "--discarded", "20"],
            Options(num_cards=50, discarded=20),
        ),
        (["--seed", "42"], Options(seed=42)),
        (["--rounds", "2"], Options(rounds=2)),
        (["--timeout-game-start=1.5"], Options(timeouts=Timeouts(game_start=1.5))),
        (["--timeout-game-end=3"], Options(timeouts=Timeouts(game_end=3))),
        (["--timeout-play=0.25"], Options(timeouts=Timeouts(play=0.25))),
        (["--memory-limit=2.5"], Options(memory_limit=2.5)),
        (["--cpus=none"], Options(cpus=None)),
        (["--debug"], Options(debug=True)),
    ],
)
def test_each_override(argv: list[str], expected: Options) -> None:
    assert options_from(*argv) == expected


def test_deal_file() -> None:
    write_json("foo.json", DEAL)
    assert options_from("--deal", "foo.json").deal == Deal.load("foo.json")


def test_deal_file_replaces_the_deal_in_the_options() -> None:
    write_json("sweepstone.json", {"deal": DEAL})
    write_json("foo.json", OTHER_DEAL)
    assert options_from("--deal", "foo.json").deal == Deal.load("foo.json")


def test_random_deals_drop_the_deal_in_the_options() -> None:
    write_json("sweepstone.json", {"deal": DEAL})
    assert options_from("--deal", "-").deal is None
    assert options_from("--deal", "-", "--num-cards", "20").num_cards == 20


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (["--deal", "foo.json", "--num-cards=12"], "there is a fixed deal"),
        (["--num-cards", "13"], "Can't deal 3 cards"),
        (["--num-cards", "20", "--discarded", "19"], "Invalid discarded"),
        (["--cpus=1.5"], "Invalid cpus"),
        (["--cpus=0"], "Invalid cpus"),
        (["--seed=1.5"], "Invalid seed"),
        (["--timeout-play=0"], "Invalid timeout play"),
    ],
)
def test_invalid_overrides_are_rejected(argv: list[str], error: str) -> None:
    write_json("foo.json", DEAL)
    with pytest.raises(ValueError, match=error):
        options_from(*argv)


def test_sizes_with_a_deal_in_the_options_are_rejected() -> None:
    write_json("sweepstone.json", {"deal": DEAL})
    with pytest.raises(ValueError, match="there is a fixed deal"):
        options_from("--discarded", "2")


# prepare-deal


def test_prepare_writes_a_deal_in_each_directory(tmp_path: Path) -> None:
    options = Options(num_cards=30, discarded=6, seed=1, debug=True)
    directories = prepare_deal(options, 3, tmp_path / "deals")
    assert [d.name for d in directories] == ["000", "001", "002"]
    deals = list()
    for directory in directories:
        deal_options = Options.load(directory / "sweepstone.json")
        # The options of the games are kept, with the deal
        assert deal_options.debug is True
        deals.append(deal_options.deal)
    assert len(set(deals)) == 3


def test_prepare_with_a_seed_makes_the_same_pool(tmp_path: Path) -> None:
    pools = list()
    for name in ("a", "b"):
        deals_dir = tmp_path / name
        prepare_deal(Options(num_cards=10, discarded=2, seed=1), 2, deals_dir)
        prepare_deal(Options(num_cards=100, discarded=50, seed=1), 2, deals_dir)
        pools.append(
            [Options.load(d / "sweepstone.json") for d in find_deals(deals_dir)]
        )
    assert pools[0] == pools[1]
    # Each deal has its own draw, also with the same seed and sizes
    assert len({options.deal for options in pools[0]}) == 4


def test_prepare_adds_deals_to_the_pool(tmp_path: Path) -> None:
    deals_dir = tmp_path / "missing" / "deals"
    first = prepare_deal(Options(num_cards=10, discarded=0), 2, deals_dir)
    second = prepare_deal(Options(num_cards=20, discarded=4), 9, deals_dir)
    assert [d.name for d in first] == ["000", "001"]
    assert [d.name for d in second] == [f"{n:03d}" for n in range(2, 11)]
    deals = [Options.load(d / "sweepstone.json").deal for d in find_deals(deals_dir)]
    assert [len(deal.cards) for deal in deals] == [10] * 2 + [20] * 9
    # The deals already there are left as they are
    assert Options.load(first[0] / "sweepstone.json").deal == deals[0]


def test_deals_are_in_numeric_order(tmp_path: Path) -> None:
    deals_dir = tmp_path / "deals"
    prepare_deal(Options(), 1, deals_dir)
    # A deal numbered past 999, and directories that are not deals
    for name in ("1000", "notes", "002"):
        (deals_dir / name).mkdir()
    (deals_dir / "1000" / "sweepstone.json").write_text("{}")
    assert [d.name for d in prepare_deal(Options(), 1, deals_dir)] == ["1001"]
    assert [d.name for d in find_deals(deals_dir)] == ["000", "1000", "1001"]


# The ranking

R2D2, HAL, GREEDOR = "r2d2", "hal9000", "squillero"
PLAYERS = (R2D2, HAL, GREEDOR)
DEALS = [f"{n:02d}" for n in range(1, 11)]


def play_all(forfeits: dict[tuple[str, str], int] | None = None) -> list[GameResult]:
    """Results of each pair on each deal, twice: 1 point per game to each.

    `forfeits` gives, for some (player, deal), the number of its games on
    that deal it forfeited.
    """

    results = list()
    left = dict(forfeits or {})
    for pair in ((HAL, R2D2), (R2D2, GREEDOR), (HAL, GREEDOR)):
        for deal in DEALS:
            for _ in range(2):
                forfeited = set()
                for player in pair:
                    if left.get((player, deal), 0) > 0:
                        left[player, deal] -= 1
                        forfeited.add(player)
                results.append(GameResult(pair, deal, (1, 1), frozenset(forfeited)))
    return results


def test_ranking_without_forfeits() -> None:
    ranking = compute_ranking(PLAYERS, play_all())
    # 10 deals, twice each, against 2 opponents
    assert ranking.points == {R2D2: 40, HAL: 40, GREEDOR: 40}
    assert ranking.games == ranking.points
    assert not ranking.removed and not ranking.void_deals


def test_forfeit_removes_the_deal() -> None:
    ranking = compute_ranking(PLAYERS, play_all({(R2D2, "03"): 1}))
    assert ranking.void_deals == {"03"}
    assert not ranking.removed
    # Nobody scores on deal 3, not even the players that did not play R2/D2
    assert ranking.points == {R2D2: 36, HAL: 36, GREEDOR: 36}


def test_evaluation_example() -> None:
    forfeits = {(R2D2, "03"): 1, (HAL, "05"): 1, (HAL, "07"): 1}
    ranking = compute_ranking(PLAYERS, play_all(forfeits))
    assert ranking.removed == {HAL}
    # Deals 5 and 7 are valid again; deal 3 is still removed
    assert ranking.void_deals == {"03"}
    # The games against HAL-9000 don't count
    assert ranking.points == {R2D2: 18, GREEDOR: 18}
    assert ranking.forfeits[HAL] == {"05", "07"}


def test_forfeits_on_the_same_deal_count_once() -> None:
    ranking = compute_ranking(PLAYERS, play_all({(HAL, "05"): 4}))
    assert not ranking.removed
    assert ranking.void_deals == {"05"}


def test_deal_forfeited_by_two_players() -> None:
    forfeits = {(HAL, "05"): 1, (HAL, "07"): 1, (R2D2, "05"): 1}
    ranking = compute_ranking(PLAYERS, play_all(forfeits))
    assert ranking.removed == {HAL}
    # R2/D2 forfeited on deal 5 too: it stays removed
    assert ranking.void_deals == {"05"}


# The qualifier


def test_qualifying_totals() -> None:
    results = [
        GameResult((R2D2, GREEDOR), "01", (10, 5), frozenset()),
        GameResult((R2D2, GREEDOR), "02", (10, 5), frozenset()),
        # The other deals don't count
        GameResult((R2D2, GREEDOR), "03", (0, 100), frozenset()),
        GameResult((HAL, GREEDOR), "01", (5, 5), frozenset()),
        GameResult((HAL, GREEDOR), "02", (7, 7), frozenset()),
        # Nor do the games between other players
        GameResult((HAL, R2D2), "01", (100, 0), frozenset()),
    ]
    totals = qualifying_totals(results, GREEDOR, ["01", "02"])
    assert totals == {R2D2: (20, 10), HAL: (12, 12)}


# All the steps, with real processes


def make_submissions(tmp_path: Path) -> Path:
    """Greedor and some test players, as submissions."""
    submissions = tmp_path / "submissions"
    for handle, source in [
        ("squillero", PROJECT / "submissions/squillero/player.py"),
        ("alpha", PROJECT / "tests/players/smallest.py"),
        # A team: the same player, with the same NAME
        ("alpha2", PROJECT / "tests/players/smallest.py"),
        ("beta", PROJECT / "tests/players/idle.py"),
        ("delta", PROJECT / "tests/players/no_super.py"),
        # A copy of Greedor, with its NAME
        ("epsilon", PROJECT / "submissions/squillero/player.py"),
    ]:
        (submissions / handle).mkdir(parents=True)
        shutil.copy(source, submissions / handle / "player.py")
    # Only player.py is a submission: the other files are ignored
    shutil.copy(PROJECT / "tests/players/no_super.py", submissions / "alpha")
    (submissions / "gamma").mkdir()
    shutil.copy(PROJECT / "tests/players/smallest.py", submissions / "gamma")
    return submissions


GREEDOR_NAME, SMALLEST, IDLE = "Greedor the Collector", "Smallest", "Idle Forever"


def test_whole_tournament(tmp_path: Path) -> None:
    submissions = make_submissions(tmp_path)
    deals = tmp_path / "deals"
    assert (
        run(
            *["prepare-deal", "-n", "2", "-r", "2", "--seed", "1", "--num-cards", "16"],
            *["--discarded", "4"],
            *["--timeout-play", "0.3", "--timeout-game-start", "1"],
        )
        == 0
    )
    # The competitors are not known yet
    assert run("play") == 1

    assert run("qualify", "-j", "2") == 0
    qualification = Qualification.load(deals)
    assert qualification.qualifier == GREEDOR_NAME
    assert qualification.deals == ["000", "001"]
    # The players are known by their NAMEs; alpha and alpha2 are a team
    assert qualification.players == {
        "alpha": SMALLEST,
        "alpha2": SMALLEST,
        "beta": IDLE,
        "epsilon": GREEDOR_NAME,
        "squillero": GREEDOR_NAME,
    }
    # Neither Smallest nor the idle player beats Greedor; delta can't be
    # loaded; epsilon has the NAME of Greedor
    assert qualification.competitors == {}
    assert set(qualification.excluded) == {
        "alpha",
        "alpha2",
        "beta",
        "delta",
        "epsilon",
    }
    assert "not initialized" in qualification.excluded["delta"]
    assert "NAME is the one of the player to beat" in qualification.excluded["epsilon"]
    assert set(qualification.scores) == {SMALLEST, IDLE}
    # The qualification keeps no result in the deals
    assert sorted(p.name for p in (deals / "000").iterdir()) == ["sweepstone.json"]

    # With --all, all the loadable players run, Greedor included
    assert run("qualify", "--all") == 0
    qualification = Qualification.load(deals)
    assert set(qualification.competitors) == {SMALLEST, IDLE, GREEDOR_NAME}
    assert set(qualification.excluded) == {"delta", "epsilon"}
    assert qualification.submissions_of(SMALLEST) == ["alpha", "alpha2"]
    # The previous list of competitors is kept, renamed with the date and time
    [old_list] = deals.glob("competitors-*.json")
    assert json.loads(old_list.read_text())["competitors"] == {}
    # A third run keeps the second list, even within the same second
    assert run("qualify", "--all") == 0
    assert len(list(deals.glob("competitors-*.json"))) == 2

    assert run("play", "-j", "2") == 0
    for pair in (f"{IDLE} - {SMALLEST}", f"{GREEDOR_NAME} - {SMALLEST}"):
        result = json.loads((deals / f"000/{pair}.json").read_text())
        # Two rounds, each player moving first once in each, also against the
        # qualifier, whose qualifying match had one round
        assert [game["round"] for game in result["games"]] == [0, 0, 1, 1]
        assert [game["first"] for game in result["games"]] == pair.split(" - ") * 2
    # Playing again skips the matches already played
    match_file = deals / f"000/{IDLE} - {SMALLEST}.json"
    before = match_file.stat().st_mtime_ns
    assert run("play") == 0
    assert match_file.stat().st_mtime_ns == before

    ranking = tournament.rank(deals)
    # The idle player forfeits on both deals
    assert ranking.removed == {IDLE}
    assert set(ranking.points) == {SMALLEST, GREEDOR_NAME}

    # A player whose NAME changed since the qualification can't play
    player = submissions / "alpha/player.py"
    player.write_text(player.read_text().replace('"Smallest"', '"Smallest v2"'))
    assert run("prepare-deal", "-n", "1", "--seed", "1", "--num-cards", "16") == 0
    assert run("play") == 1


def test_qualify_prepares_the_qualifying_deals(tmp_path: Path) -> None:
    (tmp_path / "submissions/squillero").mkdir(parents=True)
    shutil.copy(
        PROJECT / "submissions/squillero/player.py", tmp_path / "submissions/squillero"
    )
    write_json("sweepstone.json", {"num_cards": 10, "discarded": 2, "seed": 1})
    assert run("qualify") == 0
    deal_dirs = find_deals(tmp_path / "deals")
    assert [d.name for d in deal_dirs] == ["000", "001", "002", "003", "004"]
    # The deals follow sweepstone.json
    assert len(Options.load(deal_dirs[0] / "sweepstone.json").deal.cards) == 10
    assert Qualification.load(tmp_path / "deals").deals == [d.name for d in deal_dirs]
