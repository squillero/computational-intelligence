# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""The pool of deals: one directory for each deal, with its `deal.json`."""

import random
from dataclasses import replace
from pathlib import Path

from sweepstone._logger import sweepstone_logger as logger
from sweepstone._options import Options

__all__ = [
    "DEAL_FILE",
    "DEFAULT_OPTIONS",
    "find_deals",
    "has_deals",
    "load_options",
    "prepare_deal",
    "warn_if_random",
]

DEFAULT_OPTIONS = Path("sweepstone.json")
DEAL_FILE = "deal.json"


def prepare_deal(options: Options, num_deals: int, deals_dir: Path) -> list[Path]:
    """Adds `num_deals` deals to the pool, each in a directory of `deals_dir`.

    The deals are numbered 000, 001, ..., after those already in the pool,
    and each directory holds the options and the deal, in `deal.json`.
    `deals_dir` is created if needed. With a seed, each deal is drawn from
    the seed and its number, so that the same calls of `prepare_deal` make
    the same pool.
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
        replace(options, deal=options.make_deal(rng)).save(directory / DEAL_FILE)
    if num_deals == 1:
        logger.info("Added deal %s to %s", directories[0].name, deals_dir)
    else:
        logger.info(
            "Added %d deals to %s: %s to %s",
            num_deals,
            deals_dir,
            directories[0].name,
            directories[-1].name,
        )
    return directories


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


def load_options(path: Path | None = None) -> Options:
    """Reads the options of the games from `path`, or from `sweepstone.json`.

    Without `path`, a missing `sweepstone.json` gives the default options.
    """
    if path is None and not DEFAULT_OPTIONS.exists():
        logger.info("No %s: using the default options", DEFAULT_OPTIONS)
        return Options()
    if path is not None and not path.is_file():
        raise FileNotFoundError(
            f"No options file {path}: give an existing file with --options, or "
            f"leave --options out to use {DEFAULT_OPTIONS}"
        )
    return Options.load(path or DEFAULT_OPTIONS)


def warn_if_random(options: Options) -> None:
    """Warns that, without a deal or a seed, each run makes different deals."""
    if options.deal is None and options.seed is None:
        logger.warning(
            "No deal and no seed in the options: the pool is random, "
            "and a new run would make a different one"
        )
