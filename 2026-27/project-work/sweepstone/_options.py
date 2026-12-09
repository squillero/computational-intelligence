# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""The options of the games, read from JSON files, and the deals they make."""

import json
import random
import re
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

__all__ = ["Deal", "Directories", "Options", "Timeouts", "read_json", "to_json"]

_PILES = ("player1", "player2", "unused")
# The keys of the options in JSON; those of the object `limits`, by field
_KEYS = ("num_cards", "discarded", "deal", "seed", "rounds", "limits", "debug")
_LIMITS = {"time": "timeouts", "memory": "memory_limit", "cpu": "cpus"}


@dataclass(frozen=True)
class Timeouts:
    """The time limits of the calls to a player, in seconds."""

    load: float = 30.0  # loading the submission, `__init__` included
    game_start: float = 10.0
    play: float = 2.0

    def __post_init__(self) -> None:
        for name, value in vars(self).items():
            if not _is_positive_number(value):
                raise ValueError(
                    f"Invalid timeout {name}={value!r}: use a positive number of seconds"
                )
            # Always a float, even if given as an integer, such as 30 in JSON
            object.__setattr__(self, name, float(value))


@dataclass(frozen=True)
class Directories:
    """Where the competition keeps its files, relative to the current directory.

    Attributes
    ----------
    deals : Path
        The pool of deals, with the results of the matches.
    submissions : Path
        The submissions, one directory each, with its `player.py`; the
        player to beat is one of them.
    """

    deals: Path = Path("deals")
    submissions: Path = Path("submissions")

    @classmethod
    def from_dict(cls, data: Any, *, source: str = "directories") -> Directories:
        """Builds the directories from a JSON object of paths; all are optional."""
        _check_object(data, allowed={f.name for f in fields(cls)}, source=source)
        for name, value in data.items():
            if not isinstance(value, str) or not value:
                raise ValueError(
                    f"Invalid {name}={value!r} in {source}: use the path of a "
                    'directory, such as "deals"'
                )
        return cls(**{name: Path(value) for name, value in data.items()})

    def to_dict(self) -> dict[str, str]:
        """Returns the directories as a JSON object, which `from_dict` reads back."""
        return {name: path.as_posix() for name, path in vars(self).items()}


@dataclass(frozen=True)
class Deal:
    """A deal: the hands of the two players, and the unused cards.

    `player1` is the hand of the player that moves first, `player2` the hand
    of the other one. The three piles hold the cards from 1 to C, each once.
    """

    player1: frozenset[int]
    player2: frozenset[int]
    unused: frozenset[int]

    def __post_init__(self) -> None:
        if not self.player1 or len(self.player1) != len(self.player2):
            raise ValueError(
                f"Uneven deal: player1 has {len(self.player1)} cards, player2 has "
                f"{len(self.player2)}: give both players the same number of cards, "
                "at least one"
            )
        dealt = len(self.player1) + len(self.player2) + len(self.unused)
        if len(self.cards) != dealt:
            raise ValueError("Cards dealt twice: give each card to one pile only")
        if self.cards != set(range(1, dealt + 1)):
            raise ValueError(
                f"The deal does not hold the cards from 1 to {dealt}: "
                "list each card of the deck exactly once"
            )

    @property
    def cards(self) -> frozenset[int]:
        """All the cards of the deal."""
        return self.player1 | self.player2 | self.unused

    @classmethod
    def from_dict(cls, data: Any, *, source: str = "deal") -> Deal:
        """Builds a deal from a JSON object with three lists of cards.

        The lists are `player1`, `player2`, and `unused`; `source` names the
        object in the error messages.
        """

        _check_object(data, allowed=set(_PILES), required=True, source=source)
        piles = dict()
        for name in _PILES:
            cards = data[name]
            if not isinstance(cards, list) or not all(_is_integer(c) for c in cards):
                raise ValueError(f"Invalid {name} in {source}: use a list of integers")
            if len(set(cards)) != len(cards):
                raise ValueError(
                    f"Repeated cards in {name} in {source}: list each card once"
                )
            piles[name] = frozenset(cards)
        return cls(**piles)

    def to_dict(self) -> dict[str, list[int]]:
        """Returns the deal as a JSON object, which `from_dict` reads back."""
        return {name: sorted(getattr(self, name)) for name in _PILES}

    @classmethod
    def load(cls, path: Path | str) -> Deal:
        """Reads a deal from a JSON file, as `from_dict` describes."""
        return cls.from_dict(read_json(Path(path)), source=str(path))


@dataclass(frozen=True)
class Options:
    """The options of the games.

    The tournament draws its deals with `make_deal`: the fixed `deal`, if
    there is one, or a random deal of `num_cards` cards, `discarded` of them
    not dealt.

    Parameters
    ----------
    num_cards : int
        The number of cards in the deck, C.
    discarded : int
        The number of cards that are not dealt; the others must be an even
        number, at least 2.
    deal : Deal | None
        A fixed deal, used for all the games; random deals if `None`.
    seed : int | None
        The seed of the random deals, to draw the same pool in each run; a
        different pool in each run if `None`.
    rounds : int
        The rounds each pair of players plays on each deal; in each round,
        each player moves first once.
    timeouts : Timeouts
        The time limits of the calls to a player.
    memory_limit : float | None
        The memory each AgentHost may allocate, in GiB; no limit if `None`.
        It is enforced only on Linux.
    cpus : int | None
        The number of CPUs each AgentHost may run on; no limit if `None`. It
        is enforced only on Linux.
    debug : bool
        Whether each player sees what is hidden in a real game: the `Status`
        it gets fills `discarded`, `opponent_hand` and `opponent_captured`.
    """

    num_cards: int = 100
    discarded: int = 10
    deal: Deal | None = None
    seed: int | None = None
    rounds: int = 1
    timeouts: Timeouts = field(default_factory=Timeouts)
    memory_limit: float | None = 8.0
    cpus: int | None = 1
    debug: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.debug, bool):
            raise TypeError(f"Invalid debug={self.debug!r}: use true or false")
        if self.memory_limit is not None and not _is_positive_number(self.memory_limit):
            raise ValueError(
                f"Invalid memory_limit={self.memory_limit!r}: "
                "use a positive number of GiB, or null for no limit"
            )
        if self.memory_limit is not None:
            # Always a float, even if given as an integer, such as 8 in JSON
            object.__setattr__(self, "memory_limit", float(self.memory_limit))
        if self.cpus is not None and not (_is_integer(self.cpus) and self.cpus > 0):
            raise ValueError(
                f"Invalid cpus={self.cpus!r}: use a positive integer, or null for no limit"
            )
        if self.seed is not None and not _is_integer(self.seed):
            raise ValueError(
                f"Invalid seed={self.seed!r}: use an integer, or null for a random pool"
            )
        if not (_is_integer(self.rounds) and self.rounds > 0):
            raise ValueError(f"Invalid rounds={self.rounds!r}: use a positive integer")
        if not (_is_integer(self.num_cards) and self.num_cards >= 2):
            raise ValueError(
                f"Invalid num_cards={self.num_cards!r}: use an integer >= 2"
            )
        if not (
            _is_integer(self.discarded) and 0 <= self.discarded <= self.num_cards - 2
        ):
            raise ValueError(
                f"Invalid discarded={self.discarded!r}: use an integer from 0 to "
                f"{self.num_cards - 2}"
            )
        if (self.num_cards - self.discarded) % 2 != 0:
            raise ValueError(
                f"Can't deal {self.num_cards - self.discarded} cards to two players: "
                "the cards left after discarding must be an even number"
            )

    def make_deal(self, rng: random.Random) -> Deal:
        """Returns the fixed deal, or a random one drawn with `rng`."""

        if self.deal is not None:
            return self.deal
        cards = list(range(1, self.num_cards + 1))
        rng.shuffle(cards)
        hand_size = (self.num_cards - self.discarded) // 2
        return Deal(
            player1=frozenset(cards[:hand_size]),
            player2=frozenset(cards[hand_size : 2 * hand_size]),
            unused=frozenset(cards[2 * hand_size :]),
        )

    @classmethod
    def from_dict(cls, data: Any, *, source: str = "options") -> Options:
        """Builds the options from a JSON object.

        All the keys of the object are optional:

        - `num_cards`, an integer;
        - `discarded`, an integer, the cards that are not dealt;
        - `deal`, an object with three lists of cards, `player1`, `player2`,
          and `unused` (see `Deal.from_dict`); it can't be given together
          with `num_cards` or `discarded`, as it sets the size of the deck;
        - `seed`, an integer, or `null`;
        - `rounds`, a positive integer;
        - `limits`, an object with the limits of each player:
          - `time`, an object with the `Timeouts` to change;
          - `memory`, a number of GiB, or `null` for no limit;
          - `cpu`, an integer, the number of CPUs, or `null` for no limit;
        - `debug`, `true` or `false`.

        `source` names the object in the error messages.
        """

        _check_object(data, allowed=set(_KEYS), source=source)
        simple = ("num_cards", "discarded", "seed", "rounds", "debug")
        options = {key: data[key] for key in simple if key in data}
        if "deal" in data:
            if "num_cards" in data or "discarded" in data:
                raise ValueError(
                    f"Both a deal and the size of the deck in {source}: "
                    "the deal sets the size, so omit num_cards and discarded"
                )
            options["deal"] = Deal.from_dict(data["deal"], source=f"deal in {source}")
        if "limits" in data:
            limits = data["limits"]
            source = f"limits in {source}"
            _check_object(limits, allowed=set(_LIMITS), source=source)
            for key in ("memory", "cpu"):
                if key in limits:
                    options[_LIMITS[key]] = limits[key]
            if "time" in limits:
                timeouts = limits["time"]
                known = {f.name for f in fields(Timeouts)}
                _check_object(timeouts, allowed=known, source=f"time in {source}")
                options["timeouts"] = Timeouts(**timeouts)
        return cls(**options)

    @classmethod
    def load(cls, path: Path | str) -> Options:
        """Reads the options from a JSON file, as `from_dict` describes."""
        return cls.from_dict(read_json(Path(path)), source=str(path))

    def to_dict(self) -> dict[str, Any]:
        """Returns the options as a JSON object, which `from_dict` reads back.

        With a deal, the size of the deck and the seed are left out, as the
        deal sets them.
        """

        data: dict[str, Any] = dict()
        if self.deal is None:
            data["num_cards"] = self.num_cards
            data["discarded"] = self.discarded
            data["seed"] = self.seed
        else:
            data["deal"] = self.deal.to_dict()
        data["rounds"] = self.rounds
        data["limits"] = {
            "time": vars(self.timeouts).copy(),
            "memory": self.memory_limit,
            "cpu": self.cpus,
        }
        data["debug"] = self.debug
        return data

    def save(self, path: Path | str) -> None:
        """Writes the options to a JSON file, which `load` reads back."""
        text = to_json(self.to_dict())
        Path(path).write_text(text, encoding="utf-8")


def to_json(data: Any) -> str:
    """Returns `data` as indented JSON, with each list of scalars on one line."""
    scalar = r'(?:-?[\d.]+|"[^"\n]*"|true|false|null)'
    text = json.dumps(data, indent=4)
    text = re.sub(
        rf"\[\s+({scalar}(?:,\s+{scalar})*)\s+\]",
        lambda match: "[" + re.sub(r",\n\s*", ", ", match.group(1)) + "]",
        text,
    )
    return text + "\n"


def _is_integer(value: Any) -> bool:
    """Whether `value` is an integer, but not a `bool`."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    """Whether `value` is an `int` or a `float`, but not a `bool`."""
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_positive_number(value: Any) -> bool:
    """Whether `value` is a positive `int` or `float`, but not a `bool`."""
    return _is_number(value) and value > 0


def read_json(path: Path) -> Any:
    """Reads a JSON file.

    Raises
    ------
    FileNotFoundError
        If there is no file at `path`.
    ValueError
        If the file is not valid JSON; the message names the file.
    """

    if not path.is_file():
        raise FileNotFoundError(f"No file {path}: check its name")
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except json.JSONDecodeError as problem:
        raise ValueError(
            f"Invalid JSON in {path} ({problem.msg}, line {problem.lineno} column "
            f"{problem.colno}): fix the file"
        ) from problem


def _check_object(
    data: Any, *, allowed: set[str], required: bool = False, source: str
) -> None:
    """Checks that `data` is a JSON object with the `allowed` keys only.

    With `required`, it checks that `data` has all the `allowed` keys.
    """

    if not isinstance(data, dict):
        raise TypeError(f"Invalid {source}: use a JSON object, {{...}}")
    if unknown := data.keys() - allowed:
        raise ValueError(
            f"Unknown keys in {source}: {', '.join(sorted(unknown))}; "
            f"the valid ones are {', '.join(sorted(allowed))}"
        )
    if required and (missing := allowed - data.keys()):
        raise ValueError(f"Missing keys in {source}: {', '.join(sorted(missing))}")
