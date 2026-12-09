# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Tests the options, reading them from JSON files, and the deals they make."""

import json
import random
from pathlib import Path

import pytest

from sweepstone._options import Deal, Options, Timeouts

DEAL = {"player1": [1, 4, 6, 9], "player2": [2, 3, 7, 10], "unused": [5, 8]}
SMALL_DEAL = Deal(
    player1=frozenset({1, 4, 6, 9}),
    player2=frozenset({2, 3, 7, 10}),
    unused=frozenset({5, 8}),
)


def write_json(path: Path, data: object) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_defaults_match_package_md() -> None:
    options = Options()
    assert (options.num_cards, options.discarded, options.deal) == (100, 10, None)
    assert options.seed is None
    assert options.timeouts == Timeouts(load=30, game_start=10, play=2)
    assert (options.memory_limit, options.cpus, options.debug) == (8, 1, False)


def test_shipped_options_are_those_of_init() -> None:
    # The defaults, with the seed that `sweepstone-cup.py init` writes
    shipped = Options.load(Path(__file__).parent.parent / "sweepstone.json")
    assert shipped == Options(seed=42)


def test_empty_object_gives_defaults() -> None:
    assert Options.from_dict({}) == Options()


def test_load_options(tmp_path: Path) -> None:
    data = {
        "num_cards": 20,
        "discarded": 4,
        "seed": 42,
        "rounds": 3,
        "timeouts": {"play": 0.5},
        "debug": True,
    }
    options = Options.load(write_json(tmp_path / "options.json", data))
    assert (options.num_cards, options.discarded) == (20, 4)
    assert (options.seed, options.rounds) == (42, 3)
    # The other timeouts keep their default
    assert options.timeouts == Timeouts(play=0.5)
    assert options.debug is True


def test_limits_are_floats() -> None:
    options = Options.from_dict({"timeouts": {"load": 60, "play": 1}, "memory_limit": 4})
    assert all(isinstance(t, float) for t in vars(options.timeouts).values())
    assert isinstance(options.memory_limit, float)
    assert isinstance(Options(memory_limit=None).memory_limit, type(None))


@pytest.mark.parametrize("memory_limit", [2.5, 16, None])
def test_memory_limit(memory_limit: float | None) -> None:
    assert (
        Options.from_dict({"memory_limit": memory_limit}).memory_limit == memory_limit
    )


@pytest.mark.parametrize("cpus", [1, 4, None])
def test_cpus(cpus: int | None) -> None:
    assert Options.from_dict({"cpus": cpus}).cpus == cpus


def test_deal_in_options() -> None:
    assert Options.from_dict({"deal": DEAL}).deal == SMALL_DEAL


def test_deal_from_its_own_file(tmp_path: Path) -> None:
    assert Deal.load(write_json(tmp_path / "deal.json", DEAL)) == SMALL_DEAL


def test_fixed_deal_is_always_made() -> None:
    options = Options(deal=SMALL_DEAL)
    rng = random.Random(1)
    assert all(options.make_deal(rng) == SMALL_DEAL for _ in range(5))


@pytest.mark.parametrize(
    ("num_cards", "discarded"), [(2, 0), (3, 1), (11, 1), (11, 9), (100, 0), (100, 50)]
)
def test_random_deals_have_the_sizes_of_the_options(
    num_cards: int, discarded: int
) -> None:
    deal = Options(num_cards=num_cards, discarded=discarded).make_deal(random.Random())
    assert deal.cards == set(range(1, num_cards + 1))
    assert len(deal.unused) == discarded
    assert len(deal.player1) == len(deal.player2) >= 1


def test_seed_makes_the_same_pool() -> None:
    options = Options(num_cards=50, discarded=20, seed=7)
    pools = list()
    for _ in range(2):
        rng = random.Random(options.seed)
        pools.append([options.make_deal(rng) for _ in range(3)])
    assert pools[0] == pools[1]
    assert len(set(pools[0])) == 3


@pytest.mark.parametrize(
    ("data", "error"),
    [
        ({"num_card": 10}, "Unknown keys in options: num_card"),
        ({"num_discarded": 10}, "Unknown keys in options: num_discarded"),
        ({"timeouts": {"move": 1}}, "Unknown keys in timeouts"),
        ({"timeouts": {"play": -1}}, "Invalid timeout play"),
        ({"timeouts": {"play": "fast"}}, "Invalid timeout play"),
        ({"num_cards": 1}, "Invalid num_cards"),
        ({"num_cards": 12.5}, "Invalid num_cards"),
        ({"num_cards": [10, 100]}, "Invalid num_cards"),
        ({"discarded": 0.1}, "Invalid discarded"),
        ({"discarded": -2}, "Invalid discarded"),
        ({"discarded": [0, 50]}, "Invalid discarded"),
        ({"discarded": "10%"}, "Invalid discarded"),
        # Each player needs at least one card
        ({"num_cards": 10, "discarded": 10}, "Invalid discarded"),
        ({"num_cards": 10, "discarded": 9}, "Invalid discarded"),
        ({"num_cards": 10, "discarded": 3}, "Can't deal 7 cards to two players"),
        ({"num_cards": 21}, "Can't deal 11 cards to two players"),
        ({"seed": 1.5}, "Invalid seed"),
        ({"rounds": 0}, "Invalid rounds"),
        ({"rounds": 1.5}, "Invalid rounds"),
        ({"memory_limit": 0}, "Invalid memory_limit"),
        ({"memory_limit": "8G"}, "Invalid memory_limit"),
        ({"cpus": 0}, "Invalid cpus"),
        ({"cpus": 1.5}, "Invalid cpus"),
        ({"deal": DEAL | {"player1": [1, 4, 6, "9"]}}, "Invalid player1 in deal"),
        ({"deal": DEAL | {"player2": [2, 3, 7, 1]}}, "Cards dealt twice"),
        ({"deal": DEAL | {"player2": [2, 3, 7]}}, "Uneven deal"),
        ({"deal": DEAL | {"player2": [2, 3, 7, 7]}}, "Repeated cards"),
        ({"deal": {"player1": [], "player2": [], "unused": [1]}}, "Uneven deal"),
        # Ten cards, but card 10 is missing and card 11 is there
        ({"deal": DEAL | {"unused": [5, 11]}}, "cards from 1 to 10"),
        ({"deal": {"player1": [1], "player2": [2]}}, "Missing keys in deal"),
        ({"deal": DEAL, "num_cards": 10}, "Both a deal and the size"),
        ({"deal": DEAL, "discarded": 2}, "Both a deal and the size"),
    ],
)
def test_invalid_options_are_rejected(data: dict, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        Options.from_dict(data)


@pytest.mark.parametrize(
    ("data", "error"),
    [
        ({"debug": "yes"}, "Invalid debug"),
        ({"deal": "deal.json"}, "Invalid deal"),
        ({"timeouts": 1}, "Invalid timeouts"),
        ([], "Invalid options"),
    ],
)
def test_options_of_the_wrong_type_are_rejected(data: object, error: str) -> None:
    with pytest.raises(TypeError, match=error):
        Options.from_dict(data)


def test_errors_name_the_file(tmp_path: Path) -> None:
    path = write_json(tmp_path / "options.json", {"deal": DEAL | {"player2": [2, 2]}})
    with pytest.raises(ValueError, match="in deal in .*options.json"):
        Options.load(path)
