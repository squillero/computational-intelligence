# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Tests the competition: the command line, the steps, and the ranking."""

import hashlib
import importlib.util
import json
import logging
import re
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
import typer
import typer.main
from typer.testing import CliRunner

from sweepstone._competition import compute_ranking, rank
from sweepstone._deals import (
    Settings,
    find_deals,
    load_deal,
    load_settings,
    prepare_deal,
)
from sweepstone._matches import RESULTS_FILE, GameResult
from sweepstone._options import Directories, Options, Timeouts
from sweepstone._qualification import DISQUALIFIED, Qualification, qualifying_totals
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
    """Runs each test in an empty directory, with an empty `sweepstone.json`.

    The empty `sweepstone.json` gives the default directories and options.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sweepstone.json").write_text("{}", encoding="utf-8")
    return tmp_path


def write_json(path: str | Path, data: object) -> None:
    Path(path).write_text(json.dumps(data), encoding="utf-8")


COMMANDS = typer.main.get_command(cup.app)


def flags_of(command: str) -> set[str]:
    """The names of the options of a command of `sweepstone-cup.py`."""
    params = COMMANDS.commands[command].params
    options = [param for param in params if param.param_type_name == "option"]
    return {flag for param in options for flag in param.opts + param.secondary_opts}


def summary_of(output: str) -> list[str]:
    """Returns the row of the summary of `info --player`, as text."""
    rows = output[output.index("┃ Games") :].splitlines()
    [row] = [line for line in rows if line.startswith("│")]
    return [cell.strip() for cell in row.split("│")[1:-1]]


def run(*argv: str) -> int:
    """Runs `sweepstone-cup.py` with the arguments `argv`; returns the exit code."""
    result = CliRunner().invoke(cup.app, list(argv))
    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    return result.exit_code


# The options of the command line

# The size of the random deals, which prepare-deal requires
SIZE = ("--num-cards", "10", "--discarded", "2")
# The options of all the commands, after the command
COMMON_FLAGS = {"-v", "--verbose", "--debug", "-q", "--quiet", "-c", "--configuration"}
LIMIT_FLAGS = {
    "--max-time-load",
    "--max-time-game-start",
    "--max-time-play",
    "--max-memory",
    "--max-cpu",
}


def test_only_v_q_and_c_are_short() -> None:
    short = {opt for param in COMMANDS.params for opt in param.opts}
    for command in COMMANDS.commands:
        short |= flags_of(command)
    short = {flag for flag in short if not flag.startswith("--")}
    assert short == {"-v", "-q", "-c"}


def output(*argv: str) -> str:
    """Runs `sweepstone-cup.py` with the arguments `argv`; returns its output."""
    return CliRunner().invoke(cup.app, list(argv)).output.rstrip()


def test_h_is_help_everywhere() -> None:
    assert run("-h") == run("--help") == 0
    for command in COMMANDS.commands:
        assert run(command, "--help") == run(command, "-h") == 0


def test_flags_show_no_type() -> None:
    for command in COMMANDS.commands:
        text = output(command, "--help")
        # A flag, such as --force, takes no value
        assert "<bool>" not in text
        # -h is the first of the options of all the commands, and only there
        rows = [line for line in text.splitlines() if line.startswith("│ --")]
        panel = text.index("Options of all the commands")
        first = text.index("│ --", panel)
        assert text.startswith("│ --help ", first)
        assert sum(row.startswith("│ --help ") for row in rows) == 1


def test_help() -> None:
    top = output("--help")
    # The commands, and the options of all the commands, -h included
    for text in (*COMMANDS.commands, "--help", "--quiet", "--debug"):
        assert text in top
    # The repository on GitHub
    assert "https://github.com/squillero/computational-intelligence/" in top
    assert output("help") == output("-h") == top
    assert output("help", "qualify") == output("qualify", "--help")
    assert "--max-time-play" in output("help", "qualify")
    assert run("help", "nope") == 2


def test_common_options_are_those_of_each_command() -> None:
    assert not COMMANDS.params
    for command in set(COMMANDS.commands) - {"help"}:
        assert COMMON_FLAGS <= flags_of(command)
    # Not before the command
    assert run("-v", "rank") == 2


def test_options_of_each_command() -> None:
    assert flags_of("prepare-deal") - COMMON_FLAGS == {
        "--num-cards",
        "--discarded",
        "--rounds",
        "--debug-mode",
        "--no-debug-mode",
        "--seed",
    }
    assert flags_of("qualify") - COMMON_FLAGS == LIMIT_FLAGS | {
        "--no-qualifier",
        "--force-qualify",
        "--force-disqualify",
        "--jobs",
    }
    assert flags_of("info") - COMMON_FLAGS == {"--player"}
    assert flags_of("play") - COMMON_FLAGS == LIMIT_FLAGS | {
        "--deal",
        "--player",
        "--force",
        "--jobs",
    }
    assert flags_of("rank") - COMMON_FLAGS == {"--bar", "--deal", "--player"}


@pytest.mark.parametrize(
    ("default", "argv", "level"),
    [
        (None, [], logging.WARNING),
        (None, ["-v"], logging.INFO),
        (None, ["-vv"], logging.DEBUG),
        (None, ["-vvv"], logging.DEBUG),
        (None, ["--debug"], logging.DEBUG),
        (None, ["--verbose", "--debug"], logging.DEBUG),
        (None, ["-q"], logging.WARNING),
        # The default of the configuration, in any case, unless -v or -q
        ("info", [], logging.INFO),
        ("Debug", [], logging.DEBUG),
        ("DEBUG", ["-q"], logging.WARNING),
        ("warning", ["-vv"], logging.DEBUG),
    ],
)
def test_verbosity(default: str | None, argv: list[str], level: int) -> None:
    if default is not None:
        write_json("sweepstone.json", {"default_verbosity": default})
    assert run("prepare-deal", *SIZE, "--seed", "1", *argv) == 0
    assert logging.getLogger("sweepstone").level == level


def test_quiet_excludes_verbose() -> None:
    assert run("rank", "-q", "-v") == 2
    assert run("rank", "-q", "--debug") == 2


@pytest.mark.parametrize("level", ["LOUD", 1, ""])
def test_invalid_verbosity_is_rejected(level: object) -> None:
    write_json("sweepstone.json", {"default_verbosity": level})
    with pytest.raises(ValueError, match="Invalid default_verbosity"):
        load_settings()


@pytest.mark.parametrize(
    "argv",
    [
        ["-d", "pool", "rank"],
        ["prepare-deal", *SIZE, "-r", "2"],
        ["prepare-deal", *SIZE, "--deal", "deal.json"],
        ["prepare-deal", *SIZE, "-o", "other.json"],
        ["prepare-deal", *SIZE, "--max-time-play", "1"],
        ["qualify", "-a"],
        ["qualify", "-j", "2"],
        ["qualify", "-g", "Greedor the Collector"],
        ["qualify", "submissions"],
        ["play", "-j", "2"],
    ],
)
def test_old_options_are_gone(argv: list[str], tmp_path: Path) -> None:
    assert run(*argv) == 2
    assert not (tmp_path / "deals").exists()


@pytest.mark.parametrize("argv", [[], ["--num-cards", "10"], ["--discarded", "2"]])
def test_size_is_required(argv: list[str], tmp_path: Path) -> None:
    assert run("prepare-deal", *argv) == 2
    assert not (tmp_path / "deals").exists()


def test_prepare_deal_adds_one_deal(tmp_path: Path) -> None:
    for _ in range(2):
        assert run("prepare-deal", *SIZE, "--seed", "1") == 0
    assert [d.name for d in find_deals(tmp_path / "deals")] == ["000", "001"]


def test_deal_keeps_only_the_options_given(tmp_path: Path) -> None:
    assert run("prepare-deal", *SIZE) == 0
    assert run("prepare-deal", *SIZE, "--rounds", "3", "--no-debug-mode") == 0
    first, second = find_deals(tmp_path / "deals")
    assert json.loads((first / "deal.json").read_text()).keys() == {"deal"}
    assert json.loads((second / "deal.json").read_text()).keys() == {
        "deal",
        "rounds",
        "debug",
    }
    # The others come from the configuration
    configuration = Options(rounds=2, debug=True, cpus=4)
    first, second = (load_deal(d, configuration) for d in (first, second))
    assert (first.rounds, first.debug, first.cpus) == (2, True, 4)
    assert (second.rounds, second.debug, second.cpus) == (3, False, 4)
    assert len(first.deal.cards) == 10


def test_seed_from_configuration_or_command_line(tmp_path: Path) -> None:
    write_json("sweepstone.json", {"seed": 5})
    assert run("prepare-deal", *SIZE) == 0
    assert run("prepare-deal", *SIZE, "--seed", "6") == 0
    expected = prepare_deal(
        Options(num_cards=10, discarded=2, seed=5), 1, tmp_path / "a"
    )
    expected += prepare_deal(
        Options(num_cards=10, discarded=2, seed=6), 2, tmp_path / "b"
    )
    deals = [load_deal(d, Options()).deal for d in find_deals(tmp_path / "deals")]
    # Deal 001 with seed 6, as the second deal of pool b
    others = [load_deal(d, Options()).deal for d in (expected[0], expected[2])]
    assert deals == others


def test_empty_sweepstone_json_gives_defaults() -> None:
    assert load_settings() == Settings()


def test_sweepstone_json_is_read() -> None:
    write_json(
        "sweepstone.json",
        {
            "directories": {"deals": "pool"},
            "qualifier": "Smallest",
            "default_rounds": 3,
            "seed": 3,
        },
    )
    # The directories left out keep their default
    assert load_settings() == Settings(
        Directories(deals=Path("pool")), "Smallest", Options(rounds=3, seed=3)
    )


@pytest.mark.parametrize(
    ("data", "error"),
    [
        ({"num_cards": 20}, "num_cards in sweepstone.json: the size of each deal"),
        ({"discarded": 2}, "discarded in sweepstone.json"),
        ({"deal": DEAL}, "deal in sweepstone.json"),
        ({"rounds": 2}, "use default_rounds"),
        ({"default_rounds": 0}, "Invalid rounds"),
        ({"qualifier": ""}, "Invalid qualifier"),
        ({"cpus": 1}, "Unknown keys in sweepstone.json"),
    ],
)
def test_invalid_sweepstone_json_is_rejected(data: dict, error: str) -> None:
    write_json("sweepstone.json", data)
    with pytest.raises(ValueError, match=error):
        load_settings()
    assert run("prepare-deal", *SIZE) == 1


@pytest.mark.parametrize("step", ["prepare-deal", "qualify", "play", "rank"])
def test_steps_need_sweepstone_json(step: str, tmp_path: Path) -> None:
    (tmp_path / "sweepstone.json").unlink()
    with pytest.raises(FileNotFoundError, match="run `sweepstone-cup.py init`"):
        load_settings()
    argv = SIZE if step == "prepare-deal" else ()
    assert run(step, *argv) == 1
    assert not (tmp_path / "deals").exists()


def test_configuration_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="sweepstone-cup.py init -c other.json"):
        load_settings(Path("other.json"))
    assert run("init", "--deals", "pool", "-c", "other.json") == 0
    assert run("prepare-deal", *SIZE, "--configuration", "other.json") == 0
    assert [d.name for d in find_deals(tmp_path / "pool")] == ["000"]
    # sweepstone.json is left as it is
    assert load_settings() == Settings()


@pytest.mark.parametrize(
    ("directories", "error"),
    [
        ({"pool": "deals"}, "Unknown keys in directories"),
        ({"deals": ""}, "Invalid deals"),
        ({"deals": 3}, "Invalid deals"),
        ([], "Invalid directories"),
    ],
)
def test_invalid_directories_are_rejected(directories: object, error: str) -> None:
    write_json("sweepstone.json", {"directories": directories})
    with pytest.raises((TypeError, ValueError), match=error):
        load_settings()


def test_options_of_the_command_line() -> None:
    options = read_options(
        Options(cpus=2),
        num_cards=20,
        discarded=4,
        seed="none",
        rounds=2,
        debug=True,
        max_time_load=60,
        max_time_play=0.5,
        max_memory="none",
        max_cpu="4",
    )
    assert options == Options(
        num_cards=20,
        discarded=4,
        seed=None,
        rounds=2,
        debug=True,
        timeouts=Timeouts(load=60, play=0.5),
        memory_limit=None,
        cpus=4,
    )
    # An option not given keeps the value of the configuration
    assert read_options(Options(cpus=2)) == Options(cpus=2)


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"num_cards": 13, "discarded": 10}, "Can't deal 3 cards"),
        ({"num_cards": 20, "discarded": 19}, "Invalid discarded"),
        ({"max_cpu": "1.5"}, "Invalid cpus"),
        ({"max_cpu": "0"}, "Invalid cpus"),
        ({"seed": "1.5"}, "Invalid seed"),
        ({"max_time_play": 0}, "Invalid timeout play"),
    ],
)
def test_invalid_options_are_rejected(changes: dict, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        read_options(Options(), **changes)


# init


def test_every_setting_has_an_init_flag() -> None:
    assert flags_of("init") - COMMON_FLAGS == LIMIT_FLAGS | {
        "--deals",
        "--submissions",
        "--qualifier",
        "--default-verbosity",
        "--seed",
        "--default-rounds",
        "--debug-mode",
        "--no-debug-mode",
    }


def test_init_writes_the_default_options() -> None:
    Path("sweepstone.json").unlink()
    assert run("init") == 0
    data = json.loads(Path("sweepstone.json").read_text(encoding="utf-8"))
    # All the directories and options, not only those that differ from the
    # defaults, but for the size of the deals, given to prepare-deal
    assert data["directories"] == {"deals": "deals", "submissions": "submissions"}
    assert data["qualifier"] == GREEDOR_NAME
    assert list(data) == [
        "directories",
        "qualifier",
        "default_verbosity",
        "seed",
        "default_rounds",
        "limits",
        "debug",
    ]
    assert list(data["limits"]) == ["time", "memory", "cpu"]
    # The limits are written as floats, such as 30.0, not 30
    limits = data["limits"]
    assert all(isinstance(t, float) for t in limits["time"].values())
    assert isinstance(limits["memory"], float)
    # The seed is random, drawn at each init, and then kept in the file
    settings = load_settings()
    assert isinstance(settings.options.seed, int)
    assert settings == Settings(options=Options(seed=settings.options.seed))
    Path("sweepstone.json").unlink()
    assert run("init") == 0
    assert load_settings().options.seed != settings.options.seed


def test_init_writes_the_options_given() -> None:
    Path("sweepstone.json").unlink()
    argv = ["init", "--deals", "pool", "--submissions", "subs"]
    argv += ["--qualifier", SMALLEST, "--seed", "none", "--default-rounds", "3"]
    argv += ["--default-verbosity", "iNfO"]
    argv += ["--debug-mode", "--max-time-play", "0.5", "--max-time-load", "60"]
    argv += ["--max-time-game-start", "5", "--max-memory", "none", "--max-cpu", "2"]
    assert run(*argv) == 0
    assert load_settings() == Settings(
        Directories(Path("pool"), Path("subs")),
        SMALLEST,
        Options(
            seed=None,
            rounds=3,
            debug=True,
            timeouts=Timeouts(load=60, game_start=5, play=0.5),
            memory_limit=None,
            cpus=2,
        ),
        "INFO",
    )


def test_init_keeps_an_existing_file() -> None:
    write_json("sweepstone.json", {"seed": 7})
    assert run("init") == 1
    assert load_settings().options == Options(seed=7)


# prepare-deal


def test_prepare_writes_a_deal_in_each_directory(tmp_path: Path) -> None:
    options = Options(num_cards=30, discarded=6, seed=1, debug=True)
    directories = prepare_deal(options, 3, tmp_path / "deals", rounds=2)
    assert [d.name for d in directories] == ["000", "001", "002"]
    deals = list()
    for directory in directories:
        deal_options = load_deal(directory, Options())
        # The rounds given are kept, with the deal; not the other options
        assert (deal_options.rounds, deal_options.debug) == (2, False)
        deals.append(deal_options.deal)
    assert len(set(deals)) == 3


def test_prepare_with_a_seed_makes_the_same_pool(tmp_path: Path) -> None:
    pools = list()
    for name in ("a", "b"):
        deals_dir = tmp_path / name
        prepare_deal(Options(num_cards=10, discarded=2, seed=1), 2, deals_dir)
        prepare_deal(Options(num_cards=100, discarded=50, seed=1), 2, deals_dir)
        pools.append([load_deal(d, Options()) for d in find_deals(deals_dir)])
    assert pools[0] == pools[1]
    # Each deal has its own draw, also with the same seed and sizes
    assert len({options.deal for options in pools[0]}) == 4


def test_prepare_adds_deals_to_the_pool(tmp_path: Path) -> None:
    deals_dir = tmp_path / "missing" / "deals"
    first = prepare_deal(Options(num_cards=10, discarded=0), 2, deals_dir)
    second = prepare_deal(Options(num_cards=20, discarded=4), 9, deals_dir)
    assert [d.name for d in first] == ["000", "001"]
    assert [d.name for d in second] == [f"{n:03d}" for n in range(2, 11)]
    deals = [load_deal(d, Options()).deal for d in find_deals(deals_dir)]
    assert [len(deal.cards) for deal in deals] == [10] * 2 + [20] * 9
    # The deals already there are left as they are
    assert load_deal(first[0], Options()).deal == deals[0]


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

R2D2, HAL, GREEDOR = "r2d2", "hal9000", "avid-accumulator"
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
        ("avid-accumulator", PROJECT / "submissions/avid-accumulator/player.py"),
        ("alpha", PROJECT / "tests/players/smallest.py"),
        ("beta", PROJECT / "tests/players/idle.py"),
        ("delta", PROJECT / "tests/players/no_super.py"),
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


def saved_match(deal_dir: Path, *signatures: str) -> dict | None:
    """Returns the match between `signatures` in the results of a deal, if any."""
    path = deal_dir / RESULTS_FILE
    matches = json.loads(path.read_text())["matches"] if path.exists() else []
    found = [m for m in matches if sorted(m["signatures"]) == sorted(signatures)]
    return found[0] if found else None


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
    write_json("sweepstone.json", {"limits": {"time": {"play": 0.3, "game_start": 1}}})
    for _ in range(2):
        argv = ["--rounds", "2", "--seed", "1", "--num-cards", "16", "--discarded", "4"]
        assert run("prepare-deal", *argv) == 0
    # The competitors are not known yet
    assert run("play") == 1

    assert run("qualify", "--jobs", "2") == 0
    qualification = Qualification.load(deals)
    assert qualification.qualifier == GREEDOR_NAME
    assert qualification.deals == ["000", "001"]
    # The players are known by their NAMEs; alpha and alpha2 are a team
    assert qualification.players == {
        GREEDOR_NAME: ["avid-accumulator"],
        IDLE: ["beta"],
        SMALLEST: ["alpha", "alpha2"],
    }
    # Neither Smallest nor the idle player beats Greedor; delta can't be
    # loaded
    assert qualification.competitors == []
    # The players excluded, by NAME; the submissions rejected, by handle
    assert set(qualification.excluded) == {SMALLEST, IDLE}
    assert "does not beat" in qualification.excluded[SMALLEST]
    assert set(qualification.rejected) == {"delta"}
    assert "not initialized" in qualification.rejected["delta"]
    assert set(qualification.qualification) == {SMALLEST, IDLE}
    # The code of every submission is signed, even if it can't be loaded
    signatures = qualification.signatures
    assert set(signatures) == {
        "alpha",
        "alpha2",
        "beta",
        "delta",
        "avid-accumulator",
    }
    assert signatures["alpha"] == signatures["alpha2"] != signatures["beta"]
    # The qualifying matches are saved in the results of their deals, one
    # round each, known by the signatures of the code of their players
    greedor, smallest, idle = (signatures[s] for s in ("avid-accumulator", "alpha", "beta"))
    assert {p.name for p in (deals / "000").iterdir()} == {"deal.json", RESULTS_FILE}
    qualifying = saved_match(deals / "000", greedor, smallest)
    assert [game["round"] for game in qualifying["games"]] == [0, 0]
    assert saved_match(deals / "000", greedor, idle) is not None

    # With --no-qualifier, all the loadable players run, Greedor included; the
    # qualifying matches already played are not played again, and Greedor
    # never plays against itself
    assert run("qualify", "--no-qualifier") == 0
    assert saved_match(deals / "000", greedor, smallest) == qualifying
    assert saved_match(deals / "000", greedor, greedor) is None
    qualification = Qualification.load(deals)
    assert qualification.competitors == [GREEDOR_NAME, IDLE, SMALLEST]
    assert qualification.excluded == {}
    assert set(qualification.rejected) == {"delta"}
    assert qualification.submissions_of(SMALLEST) == ["alpha", "alpha2"]
    # Greedor has no totals: it played against nobody
    assert set(qualification.qualification) == {IDLE, SMALLEST}
    # The previous list of competitors is kept, renamed with the date and time
    [old_list] = deals.glob("submissions-*.json")
    assert json.loads(old_list.read_text())["competitors"] == []
    # A third run keeps the second list, even within the same second
    assert run("qualify", "--no-qualifier") == 0
    assert len(list(deals.glob("submissions-*.json"))) == 2

    assert run("play", "--jobs", "2") == 0
    for pair in ((idle, smallest), (greedor, smallest)):
        match = saved_match(deals / "000", *pair)
        # Two rounds, each player moving first once in each, also against the
        # qualifier, whose qualifying match had one round
        assert [game["round"] for game in match["games"]] == [0, 0, 1, 1]
        assert [game["first"] for game in match["games"]] == [0, 1, 0, 1]
    # Against the qualifier, only the second round was played: the first is
    # the qualifying one
    match = saved_match(deals / "000", greedor, smallest)
    assert match["games"][:2] == qualifying["games"]
    # Playing again skips the matches already played
    results_file = deals / "000" / RESULTS_FILE
    before = results_file.stat().st_mtime_ns
    assert run("play") == 0
    assert results_file.stat().st_mtime_ns == before

    ranking = rank(deals, Options())
    # The idle player forfeits on both deals
    assert ranking.removed == {IDLE}
    assert set(ranking.points) == {SMALLEST, GREEDOR_NAME}

    # A player whose code changed since the qualification can't play
    player = submissions / "alpha/player.py"
    player.write_text(player.read_text().replace('"Smallest"', '"Smallest v2"'))
    assert (
        run("prepare-deal", "--seed", "1", "--num-cards", "16", "--discarded", "10")
        == 0
    )
    assert run("play") == 1


def test_same_name_with_different_code_is_renamed(tmp_path: Path) -> None:
    submissions = tmp_path / "submissions"
    for handle in ("avid-accumulator", "alpha", "alpha2", "alpha3"):
        (submissions / handle).mkdir(parents=True)
    shutil.copy(PROJECT / "submissions/avid-accumulator/player.py", submissions / "avid-accumulator")
    for handle in ("alpha", "alpha2", "alpha3"):
        shutil.copy(
            PROJECT / "tests/players/smallest.py", submissions / handle / "player.py"
        )
    team_member(submissions / "alpha2/player.py")
    # alpha3 has a helper more: same NAME, different code
    (submissions / "alpha3/helper.py").write_text("X = 1\n")
    deals = tmp_path / "deals"
    assert (
        run("prepare-deal", "--seed", "1", "--num-cards", "16", "--discarded", "10")
        == 0
    )
    # With -vv, what the players write is shown under their NAME: Greedor
    # calls ic()
    result = CliRunner().invoke(cup.app, ["qualify", "--no-qualifier", "--debug"])
    assert result.exit_code == 0
    assert f"{GREEDOR_NAME}'s output:" in result.output
    assert "ic| " in result.output

    qualification = Qualification.load(deals)
    team = tag(qualification.signatures["alpha"])
    other = tag(qualification.signatures["alpha3"])
    assert re.fullmatch(r"0x[0-9A-F]{8}", team) and team != other
    team, other = f"{SMALLEST} (conflict_{team})", f"{SMALLEST} (conflict_{other})"
    # The players are the only record of the conflict
    assert qualification.players == {
        GREEDOR_NAME: ["avid-accumulator"],
        team: ["alpha", "alpha2"],
        other: ["alpha3"],
    }
    assert qualification.competitors == sorted(qualification.players)
    assert sorted(p.name for p in deals.iterdir()) == ["000", "submissions.json"]
    # The renamed players play, and are ranked, under their new NAMEs; the
    # matches against Greedor are those of the qualification
    codes = qualification.player_signatures()
    assert saved_match(deals / "000", codes[team], codes[other]) is None
    assert run("play") == 0
    assert saved_match(deals / "000", codes[team], codes[other]) is not None
    assert set(rank(deals, Options()).points) == {GREEDOR_NAME, team, other}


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
    # Nor what does not look like code or data
    (tmp_path / "b/README.md").write_text("# Smallest\n")
    (tmp_path / "b/notes.txt").write_text("To do\n")
    (tmp_path / "b/data/plot.png").write_bytes(b"x")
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
        # Data, whatever the case of its extension
        (lambda d: (d / "book.SQL").write_text("SELECT 1;"), {"book.SQL"}),
        (lambda d: (d / "moves.dat").write_bytes(b"\x00"), {"moves.dat"}),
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


def test_fingerprint_of_code_that_does_not_parse(tmp_path: Path) -> None:
    # Compared as text, without its blanks
    for name, code in (
        ("a", "def f(:\n  pass\n"),
        ("b", "def f( :\n\tpass"),
        ("c", "def g(:"),
    ):
        (tmp_path / name).mkdir()
        (tmp_path / name / "broken.py").write_text(code)
    a, b, c = (fingerprint(tmp_path / name) for name in "abc")
    assert a == b != c


def replace_in(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def test_qualify_checks_its_input(tmp_path: Path) -> None:
    submissions = tmp_path / "submissions"
    # Without the directory of the submissions
    assert run("qualify") == 1
    # Without deals
    (submissions / "alpha").mkdir(parents=True)
    shutil.copy(PROJECT / "tests/players/smallest.py", submissions / "alpha")
    assert run("qualify") == 1
    # Without the player to beat
    assert run("prepare-deal", *SIZE, "--seed", "1") == 0
    assert run("qualify") == 1
    # With the player to beat, but not in the given directory
    for handle in ("avid-accumulator", "epsilon"):
        (submissions / handle).mkdir()
        shutil.copy(PROJECT / "submissions/avid-accumulator/player.py", submissions / handle)
    write_json("sweepstone.json", {"directories": {"submissions": "nowhere"}})
    assert run("qualify") == 1
    # With two players with the NAME of the player to beat
    write_json("sweepstone.json", {})
    assert run("qualify") == 1
    # With another player to beat, which is not there
    write_json("sweepstone.json", {"qualifier": "Nobody"})
    assert run("qualify") == 1
    # No run wrote the list of competitors
    assert not (tmp_path / "deals/submissions.json").exists()


def test_qualify_ignores_the_directories_starting_with_underscore(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    submissions = tmp_path / "submissions"
    for handle, source in [
        ("avid-accumulator", PROJECT / "submissions/avid-accumulator/player.py"),
        ("alpha", PROJECT / "tests/players/smallest.py"),
        # Neither loaded nor signed: no_super can't even be loaded
        ("_draft", PROJECT / "tests/players/idle.py"),
        ("_broken", PROJECT / "tests/players/no_super.py"),
    ]:
        (submissions / handle).mkdir(parents=True)
        shutil.copy(source, submissions / handle / "player.py")
    assert run("prepare-deal", *SIZE, "--seed", "1") == 0
    with caplog.at_level(logging.INFO, logger="sweepstone"):
        assert run("qualify", "-v") == 0
    for handle in ("_draft", "_broken"):
        directory = Path("submissions", handle)
        assert f"Ignoring {directory}: name starting with '_'" in caplog.text
    qualification = Qualification.load(tmp_path / "deals")
    assert set(qualification.signatures) == {"avid-accumulator", "alpha"}
    assert qualification.players == {GREEDOR_NAME: ["avid-accumulator"], SMALLEST: ["alpha"]}
    assert qualification.rejected == {}


def test_qualify_tells_only_who_can_run(tmp_path: Path) -> None:
    make_submissions(tmp_path)
    assert run("prepare-deal", *SIZE, "--seed", "1") == 0
    # The table tells only who can run and who can't, not why
    result = CliRunner().invoke(cup.app, ["qualify", "--no-qualifier"])
    assert result.exit_code == 0
    assert "✘" in result.output and "Qualified" in result.output
    # The headings, maybe wrapped on more lines, joined
    lines = [x.split("┃")[1:-1] for x in result.output.splitlines() if x[:1] == "┃"]
    columns = [" ".join(" ".join(column).split()) for column in zip(*lines)]
    assert columns[:3] == ["ID", "Player", "Submission"]
    # Against the qualifier, which is not listed, even when it runs
    assert GREEDOR_NAME in columns[4]
    rows = [x for x in result.output.splitlines() if x[:1] == "│"]
    assert not [row for row in rows if GREEDOR_NAME in row]
    assert "the qualifier" not in result.output
    assert "can't be loaded" not in result.output
    assert "no reply after" not in result.output
    # info --player tells why: the idle player never moves, so it forfeited
    # Wide enough for the reasons not to wrap
    wide = {"COLUMNS": "200"}
    result = CliRunner().invoke(cup.app, ["info", "--player", IDLE], env=wide)
    assert result.exit_code == 0
    # Games, points, and deals forfeited
    assert summary_of(result.output)[2] == "1"
    assert "play(): no reply after" in result.output
    # And why a submission is no player
    result = CliRunner().invoke(cup.app, ["info", "--player", "delta"])
    assert "is no player: can't be loaded: ValueError" in " ".join(
        result.output.split()
    )


def test_qualify_forces_players_in_and_out(tmp_path: Path) -> None:
    make_submissions(tmp_path)
    assert run("prepare-deal", *SIZE, "--seed", "1") == 0
    deals = tmp_path / "deals"
    assert run("qualify") == 0
    assert Qualification.load(deals).competitors == []
    # The ids: Greedor 1, Idle Forever 2, Smallest 3; by id, NAME, or
    # submission, whatever the scores
    argv = ["--force-qualify", "3", "--force-qualify", "beta"]
    assert run("qualify", *argv, "--force-disqualify", SMALLEST) == 1
    assert run("qualify", *argv) == 0
    qualification = Qualification.load(deals)
    assert qualification.competitors == [IDLE, SMALLEST]
    assert qualification.excluded == {}
    # Out, even with --no-qualifier; the qualifier is just not a competitor
    argv = ["--no-qualifier", "--force-disqualify", "alpha2"]
    assert run("qualify", *argv, "--force-disqualify", GREEDOR_NAME) == 0
    qualification = Qualification.load(deals)
    assert qualification.competitors == [IDLE]
    assert qualification.excluded == {SMALLEST: DISQUALIFIED}
    # Until the next qualify
    assert run("qualify") == 0
    assert Qualification.load(deals).competitors == []
    # Checked before anything is played, or written
    backups = len(list(deals.glob("submissions-*.json")))
    for player in ("Nobody", "delta"):
        assert run("qualify", "--force-qualify", player) == 1
    assert len(list(deals.glob("submissions-*.json"))) == backups


FAILING = """
import sweepstone


class Player(sweepstone.Player):
    NAME = "Always Failing"
    AUTHOR = "Test"
    POLITO_ID = "s000000"

    def game_start(self, status: sweepstone.Status) -> None:
        pass

    def play(self, status: sweepstone.Status) -> int:
        raise ValueError("failing on purpose")
"""


def test_qualify_plays_all_the_games_after_two_forfeits(tmp_path: Path) -> None:
    submissions = make_submissions(tmp_path)
    (submissions / "failing").mkdir()
    (submissions / "failing/player.py").write_text(FAILING)
    for _ in range(3):
        assert run("prepare-deal", *SIZE, "--seed", "1") == 0
    assert run("qualify", "--no-qualifier") == 0
    # All the games are played, even after two forfeited deals
    qualification = Qualification.load(tmp_path / "deals")
    failing = qualification.signatures["failing"]
    deals = sorted((tmp_path / "deals").glob("*/results.json"))
    played = [
        sum(failing in m["signatures"] for m in json.loads(p.read_text())["matches"])
        for p in deals
    ]
    assert played == [1, 1, 1]
    # Why, on a line for each deal
    argv = ["info", "--player", "failing"]
    result = CliRunner().invoke(cup.app, argv, env={"COLUMNS": "200"})
    assert summary_of(result.output)[2] == "3"
    assert result.output.count("play(): ValueError: failing on purpose") >= 3
    # Without --no-qualifier, out whatever its score, as in the competition
    assert CliRunner().invoke(cup.app, ["qualify"]).exit_code == 0
    qualification = Qualification.load(tmp_path / "deals")
    assert "Always Failing" in qualification.excluded


@pytest.mark.parametrize("everyone", [False, True])
def test_qualify_twice_plays_no_game(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, everyone: bool
) -> None:
    make_submissions(tmp_path)
    for _ in range(2):
        assert run("prepare-deal", *SIZE, "--seed", "1") == 0
    argv = ["qualify", "-v", *(["--no-qualifier"] if everyone else [])]
    assert run(*argv) == 0
    first = Qualification.load(tmp_path / "deals")
    files = sorted((tmp_path / "deals").glob(f"*/{RESULTS_FILE}"))
    assert len(files) == 2
    before = [path.stat().st_mtime_ns for path in files]
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="sweepstone"):
        assert run(*argv) == 0
    # All the results are already there: no game is played, nothing written
    assert "0 to play" in caplog.text
    assert " vs. " not in caplog.text
    assert [path.stat().st_mtime_ns for path in files] == before
    # And the outcome is the same
    second = Qualification.load(tmp_path / "deals")
    assert second.qualification == first.qualification
    assert second.competitors == first.competitors


def test_play_keeps_the_games_of_a_player_renamed_by_a_conflict(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    submissions = tmp_path / "submissions"
    for handle, source in [
        ("avid-accumulator", PROJECT / "submissions/avid-accumulator/player.py"),
        ("alpha", PROJECT / "tests/players/smallest.py"),
    ]:
        (submissions / handle).mkdir(parents=True)
        shutil.copy(source, submissions / handle / "player.py")
    for _ in range(2):
        assert run("prepare-deal", *SIZE, "--seed", "1") == 0
    assert run("qualify", "--no-qualifier") == 0
    assert run("play") == 0
    # Another player with the same NAME, but other code: alpha is renamed
    (submissions / "gamma").mkdir()
    code = (PROJECT / "tests/players/smallest.py").read_text("utf-8")
    (submissions / "gamma/player.py").write_text(code + "\nOTHER = 1\n", "utf-8")
    assert run("qualify", "--no-qualifier") == 0
    players = Qualification.load(tmp_path / "deals").players
    [renamed] = [name for name, team in players.items() if team == ["alpha"]]
    assert renamed.startswith(f"{SMALLEST} (conflict_0x")
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="sweepstone"):
        assert run("play", "-vv") == 0
    # On each deal, Greedor against alpha is already played, whatever the
    # NAME of alpha, and against gamma by the qualification: only alpha
    # against gamma is new
    assert "6 matches: 4 already played, 2 to play" in caplog.text
    # Their games are shown by the NAMEs in submissions.json, not by the
    # NAME both have in their code
    games = [
        record.getMessage()
        for record in caplog.records
        if re.fullmatch(r".+ -?\d+ - -?\d+ .+", record.getMessage())
    ]
    # The games already played are shown too: 2 on each of the 6 matches
    assert len(games) == 12
    new = [game for game in games if game.count(f"{SMALLEST} (conflict_0x") == 2]
    assert len(new) == 4


def test_qualify_with_only_the_player_to_beat(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "submissions/avid-accumulator").mkdir(parents=True)
    shutil.copy(
        PROJECT / "submissions/avid-accumulator/player.py", tmp_path / "submissions/avid-accumulator"
    )
    assert run("prepare-deal", *SIZE, "--seed", "1") == 0
    with caplog.at_level(logging.WARNING, logger="sweepstone"):
        assert run("qualify") == 0
    assert "No submissions in" in caplog.text
    qualification = Qualification.load(tmp_path / "deals")
    assert qualification.competitors == []
    # So, there is nothing to rank
    assert run("rank") == 1


def test_qualifier_is_found_by_name(tmp_path: Path) -> None:
    make_submissions(tmp_path)
    assert run("prepare-deal", "--num-cards", "6", "--discarded", "2") == 0
    # Smallest is a team, alpha and alpha2: it can't be the player to beat
    write_json("sweepstone.json", {"qualifier": SMALLEST})
    assert run("qualify") == 1
    write_json("sweepstone.json", {"qualifier": IDLE})
    assert run("qualify") == 0
    qualification = Qualification.load(tmp_path / "deals")
    assert qualification.qualifier == IDLE
    assert qualification.players[IDLE] == ["beta"]
    assert set(qualification.qualification) == {GREEDOR_NAME, SMALLEST}


@pytest.mark.parametrize("step", ["play", "rank"])
def test_invalid_competitors_file_is_reported(tmp_path: Path, step: str) -> None:
    assert run("prepare-deal", *SIZE, "--seed", "1") == 0
    write_json(tmp_path / "deals/submissions.json", {"qualifier": "x"})
    with pytest.raises(ValueError, match="missing competitors.*run qualify again"):
        Qualification.load(tmp_path / "deals")
    assert run(step) == 1
