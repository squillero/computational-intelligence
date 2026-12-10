# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""The pool of deals: one directory for each deal, with its `deal.json`."""

import random
from dataclasses import dataclass, field, replace
from pathlib import Path

from sweepstone._logger import sweepstone_logger as logger
from sweepstone._options import Directories, Options, read_json, to_json

__all__ = [
    "DEAL_FILE",
    "DEFAULT_QUALIFIER",
    "DEFAULT_VERBOSITY",
    "SETTINGS_FILE",
    "VERBOSITIES",
    "Settings",
    "deal_number",
    "find_deals",
    "has_deals",
    "load_deal",
    "load_settings",
    "prepare_deal",
    "save_settings",
    "warn_if_random",
]

SETTINGS_FILE = Path("sweepstone.json")
DEFAULT_QUALIFIER = "Greedor the Collector"
# The levels of the messages on the screen, from the fewest
VERBOSITIES = ("WARNING", "INFO", "DEBUG")
DEFAULT_VERBOSITY = "WARNING"
# The options of the games given only to prepare-deal, as each deal has its own
DEAL_SIZE = ("num_cards", "discarded", "deal")


@dataclass(frozen=True)
class Settings:
    """What `sweepstone.json` holds.

    Attributes
    ----------
    directories : Directories
        Where the competition keeps its files.
    qualifier : str
        The NAME of the player to beat, one of the submissions.
    options : Options
        The options of the games.
    verbosity : str
        The level of the messages on the screen without -v, -vv or -q: one
        of `VERBOSITIES`.
    """

    directories: Directories = field(default_factory=Directories)
    qualifier: str = DEFAULT_QUALIFIER
    options: Options = field(default_factory=Options)
    verbosity: str = DEFAULT_VERBOSITY

    def __post_init__(self) -> None:
        object.__setattr__(self, "verbosity", parse_verbosity(self.verbosity))


def parse_verbosity(level: object, source: str = "verbosity") -> str:
    """Returns a level of `VERBOSITIES`, in capitals; the case is ignored."""
    if isinstance(level, str) and level.upper() in VERBOSITIES:
        return level.upper()
    raise ValueError(f"Invalid {source}={level!r}: use one of {', '.join(VERBOSITIES)}")


DEAL_FILE = "deal.json"


def prepare_deal(
    options: Options,
    num_deals: int,
    deals_dir: Path,
    rounds: int | None = None,
    debug: bool | None = None,
) -> list[Path]:
    """Adds `num_deals` deals to the pool, each in a directory of `deals_dir`.

    The deals are drawn with `options` (see `Options.make_deal`), and
    numbered 000, 001, ..., after those already in the pool; each directory
    holds the deal in `deal.json`, with `rounds` and `debug`, if given (see
    `load_deal`). `deals_dir` is created if needed. With a seed, each deal
    is drawn from the seed and its number, so that the same calls of
    `prepare_deal` make the same pool.
    """

    _check_is_directory(deals_dir)
    deals_dir.mkdir(parents=True, exist_ok=True)
    first = 1 + max((int(d.name) for d in _numbered(deals_dir)), default=-1)
    directories = [deals_dir / f"{n:03d}" for n in range(first, first + num_deals)]
    for number, directory in enumerate(directories, start=first):
        rng = random.Random(
            None if options.seed is None else f"{options.seed}:{number}"
        )
        directory.mkdir()
        data = {"deal": options.make_deal(rng).to_dict()}
        data |= {"rounds": rounds} if rounds is not None else {}
        data |= {"debug": debug} if debug is not None else {}
        (directory / DEAL_FILE).write_text(to_json(data), encoding="utf-8")
    if num_deals == 1:
        logger.info("Added deal %s to %s", deal_number(directories[0].name), deals_dir)
    else:
        logger.info(
            "Added %d deals to %s: %s to %s",
            num_deals,
            deals_dir,
            deal_number(directories[0].name),
            deal_number(directories[-1].name),
        )
    return directories


def deal_number(deal: str) -> str:
    """Returns the name of a deal as shown, in tables and messages: 7 for 007.

    The directory of a deal is named by its number with three digits, so
    that the directories sort as the deals; a name that is no number, as is.
    """
    return str(int(deal)) if deal.isdigit() else deal


def _check_is_directory(deals_dir: Path) -> None:
    """Checks that `deals_dir` is a directory, or does not exist yet."""
    if deals_dir.exists() and not deals_dir.is_dir():
        raise NotADirectoryError(
            f"{deals_dir} is a file, not a directory of deals: give the "
            "directory of the deals with -d, such as deals"
        )


def _numbered(deals_dir: Path) -> list[Path]:
    """Returns the directories of `deals_dir` named by a number, in order."""
    directories = [d for d in deals_dir.iterdir() if d.is_dir() and d.name.isdigit()]
    return sorted(directories, key=lambda d: int(d.name))


def has_deals(deals_dir: Path) -> bool:
    """Tells whether `deals_dir` holds any deal."""
    return deals_dir.is_dir() and any(
        (d / DEAL_FILE).exists() for d in _numbered(deals_dir)
    )


def find_deals(deals_dir: Path) -> list[Path]:
    """Returns the directories of the deals, in order."""
    _check_is_directory(deals_dir)
    if not deals_dir.is_dir():
        raise FileNotFoundError(f"No directory {deals_dir}: run prepare-deal first")
    deal_dirs = [d for d in _numbered(deals_dir) if (d / DEAL_FILE).exists()]
    if not deal_dirs:
        raise FileNotFoundError(f"No deals in {deals_dir}: run prepare-deal first")
    return deal_dirs


def load_deal(deal_dir: Path, options: Options) -> Options:
    """Returns the options of the games on the deal of `deal_dir`.

    Its `deal.json` holds the deal and, optionally, `rounds` and `debug`;
    the other options, and those it leaves out, are those of `options`.
    """

    path = deal_dir / DEAL_FILE
    data = read_json(path)
    allowed = {"deal", "rounds", "debug"}
    if not isinstance(data, dict) or "deal" not in data or data.keys() - allowed:
        raise ValueError(
            f"Invalid {path}: use an object with the deal, and optionally "
            "rounds and debug; prepare the deal again"
        )
    found = Options.from_dict(data, source=str(path))
    changes = {key: getattr(found, key) for key in ("rounds", "debug") if key in data}
    return replace(options, deal=found.deal, **changes)


def load_settings(path: Path = SETTINGS_FILE) -> Settings:
    """Reads `sweepstone.json`: the directories, the qualifier, and the options.

    The directories are in the object `directories`, the NAME of the player
    to beat in `qualifier`, the level of the messages in `default_verbosity`
    (any case); the other keys are the options of the games,
    with `default_rounds` for `rounds`, but for the size of the deals, which
    only `prepare-deal` takes. All the keys are optional.

    Raises
    ------
    FileNotFoundError
        If there is no `sweepstone.json`.
    """

    if not path.is_file():
        init = "init" if path == SETTINGS_FILE else f"init -c {path}"
        raise FileNotFoundError(
            f"No {path}: run `sweepstone-cup.py {init}` to write one with the "
            "defaults, then edit it"
        )
    data = read_json(path)
    settings = dict()
    if isinstance(data, dict):
        data = dict(data)
        if misplaced := [key for key in DEAL_SIZE if key in data]:
            raise ValueError(
                f"{', '.join(misplaced)} in {path}: the size of each deal is "
                "given to prepare-deal, with --num-cards and --discarded: "
                "remove it from the file"
            )
        if "rounds" in data:
            raise ValueError(
                f"rounds in {path}: use default_rounds, the rounds of the deals "
                "made by prepare-deal without --rounds"
            )
        if "default_rounds" in data:
            data["rounds"] = data.pop("default_rounds")
        if "directories" in data:
            settings["directories"] = Directories.from_dict(
                data.pop("directories"), source=f"directories in {path}"
            )
        if "qualifier" in data:
            qualifier = data.pop("qualifier")
            if not isinstance(qualifier, str) or not qualifier:
                raise ValueError(
                    f"Invalid qualifier={qualifier!r} in {path}: use the NAME of "
                    f"the player to beat, such as {DEFAULT_QUALIFIER!r}"
                )
            settings["qualifier"] = qualifier
        if "default_verbosity" in data:
            settings["verbosity"] = parse_verbosity(
                data.pop("default_verbosity"), f"default_verbosity in {path}"
            )
    settings["options"] = Options.from_dict(data, source=str(path))
    return Settings(**settings)


def save_settings(settings: Settings, path: Path = SETTINGS_FILE) -> None:
    """Writes `sweepstone.json`, which `load_settings` reads back."""
    data = {
        "directories": settings.directories.to_dict(),
        "qualifier": settings.qualifier,
        "default_verbosity": settings.verbosity,
    }
    for key, value in settings.options.to_dict().items():
        if key not in DEAL_SIZE:
            data["default_rounds" if key == "rounds" else key] = value
    path.write_text(to_json(data), encoding="utf-8")


def warn_if_random(options: Options) -> None:
    """Warns that, without a deal or a seed, each run makes different deals."""
    if options.deal is None and options.seed is None:
        logger.warning(
            "No deal and no seed in the options: the pool is random, "
            "and a new run would make a different one"
        )
