# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Tests the competition: the command line, the steps, and the ranking."""

import hashlib
import importlib.util
import json
import re
import shutil
import sys
from collections.abc import Callable
from dataclasses import fields
from pathlib import Path
from types import ModuleType

import pytest
import typer
import typer.main
from typer.testing import CliRunner

from sweepstone._competition import compute_ranking, rank
from sweepstone._deals import find_deals, prepare_deal
from sweepstone._matches import GameResult
from sweepstone._options import Deal, Options, Timeouts
from sweepstone._qualification import Qualification, qualifying_totals
from sweepstone._signature import fingerprint, signature, tag

DEAL = {"player1": [1, 4, 6, 9], "player2": [2, 3, 7, 10], "unused": [5, 8]}
OTHER_DEAL = {"player1": [1, 3, 5], "player2": [2, 4, 6], "unused": [7, 8]}
PROJECT = Path(__file__).parent.parent


def load_script(path: Path) -> ModuleType:
    """Imports the script at `path`, whose name `import` can't take."""
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # The dataclasses of the script look their module up in `sys.modules`
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# `sweepstone-cup.py` has a hyphen in its name, so it is loaded by path
cup = load_script(PROJECT / "sweepstone-cup.py")
read_options = cup.read_options


@pytest.fixture(autouse=True)
def in_tmp_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Runs each test in an empty directory, without a `sweepstone.json`."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


def write_json(path: str | Path, data: object) -> None:
    Path(path).write_text(json.dumps(data), encoding="utf-8")


PREPARE_DEAL = typer.main.get_command(cup.app).commands["prepare-deal"]


def parse_prepare_deal(*argv: str) -> dict[str, object]:
    """The options of `prepare-deal`, as the command gets them."""
    return PREPARE_DEAL.make_context("prepare-deal", list(argv)).params


def options_from(*argv: str) -> Options:
    params = parse_prepare_deal(*argv)
    return read_options(params.pop("options_file"), **params)


def run(*argv: str) -> int:
    """Runs `sweepstone-cup.py` with the arguments `argv`; returns the exit code."""
    result = CliRunner().invoke(cup.app, list(argv))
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


def test_rounds() -> None:
    assert options_from().rounds == 1
    assert options_from("-r", "3").rounds == 3
    with pytest.raises(typer.BadParameter):
        parse_prepare_deal("-r", "0")


def test_prepare_deal_adds_one_deal(tmp_path: Path) -> None:
    for _ in range(2):
        assert run("prepare-deal", "--seed", "1") == 0
    assert [d.name for d in find_deals(tmp_path / "deals")] == ["000", "001"]
    # No option sets the number of deals
    assert run("prepare-deal", "-n", "2") != 0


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


# init


def test_init_writes_the_default_options() -> None:
    assert run("init") == 0
    data = json.loads(Path("sweepstone.json").read_text(encoding="utf-8"))
    # All the options, not only those that differ from the defaults
    assert data.keys() == {f.name for f in fields(Options)} - {"deal"}
    # The limits are written as floats, such as 30.0, not 30
    assert all(isinstance(t, float) for t in data["timeouts"].values())
    assert isinstance(data["memory_limit"], float)
    assert Options.load("sweepstone.json") == Options(seed=42)


def test_init_keeps_an_existing_file() -> None:
    write_json("sweepstone.json", {"num_cards": 20})
    assert run("init") == 1
    assert Options.load("sweepstone.json") == Options(num_cards=20)


# prepare-deal


def test_prepare_writes_a_deal_in_each_directory(tmp_path: Path) -> None:
    options = Options(num_cards=30, discarded=6, seed=1, debug=True)
    directories = prepare_deal(options, 3, tmp_path / "deals")
    assert [d.name for d in directories] == ["000", "001", "002"]
    deals = list()
    for directory in directories:
        deal_options = Options.load(directory / "deal.json")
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
        pools.append([Options.load(d / "deal.json") for d in find_deals(deals_dir)])
    assert pools[0] == pools[1]
    # Each deal has its own draw, also with the same seed and sizes
    assert len({options.deal for options in pools[0]}) == 4


def test_prepare_adds_deals_to_the_pool(tmp_path: Path) -> None:
    deals_dir = tmp_path / "missing" / "deals"
    first = prepare_deal(Options(num_cards=10, discarded=0), 2, deals_dir)
    second = prepare_deal(Options(num_cards=20, discarded=4), 9, deals_dir)
    assert [d.name for d in first] == ["000", "001"]
    assert [d.name for d in second] == [f"{n:03d}" for n in range(2, 11)]
    deals = [Options.load(d / "deal.json").deal for d in find_deals(deals_dir)]
    assert [len(deal.cards) for deal in deals] == [10] * 2 + [20] * 9
    # The deals already there are left as they are
    assert Options.load(first[0] / "deal.json").deal == deals[0]


def test_deals_are_in_numeric_order(tmp_path: Path) -> None:
    deals_dir = tmp_path / "deals"
    prepare_deal(Options(), 1, deals_dir)
    # A deal numbered past 999, and directories that are not deals
    for name in ("1000", "notes", "002"):
        (deals_dir / name).mkdir()
    (deals_dir / "1000" / "deal.json").write_text("{}")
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
        ("beta", PROJECT / "tests/players/idle.py"),
        ("delta", PROJECT / "tests/players/no_super.py"),
        # A copy of Greedor, with its NAME
        ("epsilon", PROJECT / "submissions/squillero/player.py"),
    ]:
        (submissions / handle).mkdir(parents=True)
        shutil.copy(source, submissions / handle / "player.py")
    # A helper of alpha: the files other than player.py are not players
    shutil.copy(PROJECT / "tests/players/no_super.py", submissions / "alpha")
    # A team: the same player, with the same NAME, but its own AUTHOR
    shutil.copytree(submissions / "alpha", submissions / "alpha2")
    team_member(submissions / "alpha2/player.py")
    (submissions / "gamma").mkdir()
    shutil.copy(PROJECT / "tests/players/smallest.py", submissions / "gamma")
    return submissions


def team_member(path: Path) -> None:
    """Changes what may differ in the player.py of another team member.

    That is, `AUTHOR`, `POLITO_ID`, the line ends, the indentation, the
    quotes, and the comments.
    """

    text = path.read_text()
    assert 'AUTHOR = "Test"' in text and 'POLITO_ID = "s000000"' in text
    text = text.replace(
        'AUTHOR = "Test"', "AUTHOR: str = (\n        'Someone Else'\n    )"
    )
    text = text.replace('POLITO_ID = "s000000"', 'POLITO_ID = "s111111"  # me')
    text = text.replace("    ", "\t").replace("\n", "  \r\n")
    path.write_bytes(("# A comment\r\n" + text).encode())


GREEDOR_NAME, SMALLEST, IDLE = "Greedor the Collector", "Smallest", "Idle Forever"


def test_whole_competition(tmp_path: Path) -> None:
    submissions = make_submissions(tmp_path)
    deals = tmp_path / "deals"
    for _ in range(2):
        assert (
            run(
                *["prepare-deal", "-r", "2", "--seed", "1", "--num-cards", "16"],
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
        GREEDOR_NAME: ["squillero"],
        IDLE: ["beta"],
        SMALLEST: ["alpha", "alpha2"],
    }
    # Neither Smallest nor the idle player beats Greedor; delta can't be
    # loaded; epsilon has the NAME of Greedor
    assert qualification.competitors == []
    # The players excluded, by NAME; the submissions rejected, by handle
    assert set(qualification.excluded) == {SMALLEST, IDLE}
    assert "does not beat" in qualification.excluded[SMALLEST]
    assert set(qualification.rejected) == {"delta", "epsilon"}
    assert "not initialized" in qualification.rejected["delta"]
    assert "NAME is the one of the player to beat" in qualification.rejected["epsilon"]
    assert set(qualification.qualification) == {SMALLEST, IDLE}
    # The code of every submission is signed, even if it can't be loaded
    signatures = qualification.signatures
    assert set(signatures) == {
        "alpha",
        "alpha2",
        "beta",
        "delta",
        "epsilon",
        "squillero",
    }
    assert signatures["alpha"] == signatures["alpha2"] != signatures["beta"]
    assert signatures["epsilon"] == signatures["squillero"]
    # The qualification keeps no result in the deals
    assert sorted(p.name for p in (deals / "000").iterdir()) == ["deal.json"]

    # With --all, all the loadable players run, Greedor included
    assert run("qualify", "--all") == 0
    qualification = Qualification.load(deals)
    assert qualification.competitors == [GREEDOR_NAME, IDLE, SMALLEST]
    assert qualification.excluded == {}
    assert set(qualification.rejected) == {"delta", "epsilon"}
    assert qualification.submissions_of(SMALLEST) == ["alpha", "alpha2"]
    # Greedor played against itself, and the two scores are in the totals
    assert set(qualification.qualification) == {GREEDOR_NAME, IDLE, SMALLEST}
    # The previous list of competitors is kept, renamed with the date and time
    [old_list] = deals.glob("submissions-*.json")
    assert json.loads(old_list.read_text())["competitors"] == []
    # A third run keeps the second list, even within the same second
    assert run("qualify", "--all") == 0
    assert len(list(deals.glob("submissions-*.json"))) == 2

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

    ranking = rank(deals)
    # The idle player forfeits on both deals
    assert ranking.removed == {IDLE}
    assert set(ranking.points) == {SMALLEST, GREEDOR_NAME}

    # A player whose code changed since the qualification can't play
    player = submissions / "alpha/player.py"
    player.write_text(player.read_text().replace('"Smallest"', '"Smallest v2"'))
    assert run("prepare-deal", "--seed", "1", "--num-cards", "16") == 0
    assert run("play") == 1


def test_same_name_with_different_code_is_renamed(tmp_path: Path) -> None:
    submissions = tmp_path / "submissions"
    for handle in ("squillero", "alpha", "alpha2", "alpha3"):
        (submissions / handle).mkdir(parents=True)
    shutil.copy(PROJECT / "submissions/squillero/player.py", submissions / "squillero")
    for handle in ("alpha", "alpha2", "alpha3"):
        shutil.copy(
            PROJECT / "tests/players/smallest.py", submissions / handle / "player.py"
        )
    team_member(submissions / "alpha2/player.py")
    # alpha3 has a helper more: same NAME, different code
    (submissions / "alpha3/helper.py").write_text("X = 1\n")
    deals = tmp_path / "deals"
    assert run("prepare-deal", "--seed", "1", "--num-cards", "16") == 0
    assert run("qualify", "--all") == 0

    qualification = Qualification.load(deals)
    team = tag(qualification.signatures["alpha"])
    other = tag(qualification.signatures["alpha3"])
    assert re.fullmatch(r"0x[0-9A-F]{8}", team) and team != other
    team, other = f"{SMALLEST} (conflict_{team})", f"{SMALLEST} (conflict_{other})"
    # The players are the only record of the conflict
    assert qualification.players == {
        GREEDOR_NAME: ["squillero"],
        team: ["alpha", "alpha2"],
        other: ["alpha3"],
    }
    assert qualification.competitors == sorted(qualification.players)
    assert sorted(p.name for p in deals.iterdir()) == ["000", "submissions.json"]
    # The renamed players play, and are ranked, under their new NAMEs
    assert run("play") == 0
    assert (deals / f"000/{min(team, other)} - {max(team, other)}.json").exists()
    assert set(rank(deals).points) == {GREEDOR_NAME, team, other}


def test_signature_and_tag(tmp_path: Path) -> None:
    shutil.copy(PROJECT / "tests/players/smallest.py", tmp_path / "player.py")
    code = signature(fingerprint(tmp_path))
    # 512 bits, and the 32-bit BLAKE2b of them
    assert len(bytes.fromhex(code)) == 64
    digest = hashlib.blake2b(bytes.fromhex(code), digest_size=4).hexdigest()
    assert tag(code) == f"0x{digest.upper()}"


def test_fingerprint_ignores_what_editors_change(tmp_path: Path) -> None:
    for name in ("a", "b"):
        (tmp_path / name / "data").mkdir(parents=True)
        shutil.copy(
            PROJECT / "tests/players/smallest.py", tmp_path / name / "player.py"
        )
        (tmp_path / name / "data/table.json").write_text('{"a": [1, 2]}\n')
        (tmp_path / name / "weights.bin").write_bytes(bytes(range(256)))
    team_member(tmp_path / "b/player.py")
    (tmp_path / "b/data/table.json").write_text('{\r\n\t"a": [1,2]\r\n}')
    # Not part of the code
    (tmp_path / "b/__pycache__").mkdir()
    (tmp_path / "b/__pycache__/player.cpython-314.pyc").write_bytes(b"x")
    (tmp_path / "b/.DS_Store").write_bytes(b"x")
    assert fingerprint(tmp_path / "a") == fingerprint(tmp_path / "b")
    assert set(fingerprint(tmp_path / "a")) == {
        "data/table.json",
        "player.py",
        "weights.bin",
    }


@pytest.mark.parametrize(
    ("change", "files"),
    [
        # The code, even a single number
        (lambda d: replace_in(d / "player.py", "min(", "max("), {"player.py"}),
        # The NAME
        (lambda d: replace_in(d / "player.py", "Smallest", "Largest"), {"player.py"}),
        # A helper, or a file more or less
        (lambda d: (d / "helper.py").write_text("X = 1\n"), {"helper.py"}),
        (lambda d: (d / "weights.bin").write_bytes(b"\xff\xfe"), {"weights.bin"}),
        # AUTHOR counts in the files other than player.py
        (lambda d: replace_in(d / "helper.py", "1", "2"), {"helper.py"}),
    ],
)
def test_fingerprint_sees_the_code(
    tmp_path: Path, change: Callable[[Path], object], files: set[str]
) -> None:
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
        shutil.copy(
            PROJECT / "tests/players/smallest.py", tmp_path / name / "player.py"
        )
        (tmp_path / name / "helper.py").write_text("AUTHOR = 1\n")
    change(tmp_path / "b")
    a, b = fingerprint(tmp_path / "a"), fingerprint(tmp_path / "b")
    assert {f for f in a.keys() | b.keys() if a.get(f) != b.get(f)} == files


def replace_in(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def test_qualify_checks_its_input_before_preparing_deals(tmp_path: Path) -> None:
    # Without the player to beat
    assert run("qualify") == 1
    # Without the directory of the submissions
    (tmp_path / "submissions/squillero").mkdir(parents=True)
    shutil.copy(
        PROJECT / "submissions/squillero/player.py", tmp_path / "submissions/squillero"
    )
    assert run("qualify", "nowhere") == 1
    # Neither run left deals behind
    assert not (tmp_path / "deals").exists()


@pytest.mark.parametrize("step", ["play", "rank"])
def test_invalid_competitors_file_is_reported(tmp_path: Path, step: str) -> None:
    assert run("prepare-deal", "--seed", "1") == 0
    write_json(tmp_path / "deals/submissions.json", {"qualifier": "x"})
    with pytest.raises(ValueError, match="missing competitors.*run qualify again"):
        Qualification.load(tmp_path / "deals")
    assert run(step) == 1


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
    assert len(Options.load(deal_dirs[0] / "deal.json").deal.cards) == 10
    assert Qualification.load(tmp_path / "deals").deals == [d.name for d in deal_dirs]
