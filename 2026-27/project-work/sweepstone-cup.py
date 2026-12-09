# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Runs the Sweepstone competition in four steps, as docs/tournament.md says.

`init`, before them, writes the options file to edit.

\b
  init          writes sweepstone.json with all the default options of the
                games and seed 42, if it does not exist yet
  prepare-deal  adds a deal to the pool (deals/000/deal.json, then
                deals/001/deal.json, ...); run it once for each deal, with
                different options for deals of different sizes
  qualify       plays each submission against Greedor on the first 5 deals, and
                writes the players, their submissions, and the competitors
                in deals/submissions.json; if there are no deals yet, it
                prepares those 5 first
  play          plays, on each deal, all the matches between the competitors,
                and writes the results of each one in deals/D/A - B.json, A
                and B being the NAMEs of the players
  rank          reads the results, and prints the ranking

`qualify` plays all the submissions again at each run, keeping the previous
qualification renamed with the date and time; `play` skips the matches whose
results already exist: run it again to go on after an interruption.
"""

import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import fields, replace
from pathlib import Path
from typing import Annotated

import typer

from sweepstone._competition import play, rank
from sweepstone._deals import (
    DEFAULT_OPTIONS,
    load_options,
    prepare_deal,
    warn_if_random,
)
from sweepstone._logger import sweepstone_logger as logger
from sweepstone._options import Deal, Options, Timeouts
from sweepstone._qualification import (
    DEFAULT_QUALIFIER,
    DEFAULT_SUBMISSIONS,
    qualify,
)
from sweepstone._signature import PLAYER_FILE

DEFAULT_DEALS = Path("deals")
INIT_SEED = 42  # the seed init writes, so the pool is reproducible


# The command line

app = typer.Typer(help=__doc__, add_completion=False, no_args_is_help=True)
GAMES = "Options of the games (each one overrides the one in the options file)"


@app.callback()
def common_options(
    ctx: typer.Context,
    verbose: Annotated[
        bool, typer.Option("-v", "--verbose", help="Log every game.")
    ] = False,
    deals: Annotated[
        Path,
        typer.Option(
            "-d", "--deals", metavar="DIR", help="The directory of the deals."
        ),
    ] = DEFAULT_DEALS,
) -> None:
    """Sets the options of all the steps, which come before the step."""
    if verbose:
        logger.setLevel(logging.DEBUG)
    ctx.obj = deals


@app.command("init")
def init_command() -> None:
    """Writes sweepstone.json with all the default options, and a seed."""
    with _errors_reported():
        if DEFAULT_OPTIONS.exists():
            raise FileExistsError(
                f"{DEFAULT_OPTIONS} already exists: edit it, or delete it to "
                "start again from the defaults"
            )
        Options(seed=INIT_SEED).save(DEFAULT_OPTIONS)
        logger.info("Wrote the default options in %s", DEFAULT_OPTIONS)


@app.command("prepare-deal")
def prepare_deal_command(
    ctx: typer.Context,
    options_file: Annotated[
        Path | None,
        typer.Option(
            "-o",
            "--options",
            metavar="FILE",
            show_default=str(DEFAULT_OPTIONS),
            help="JSON file with the options of the games.",
        ),
    ] = None,
    num_cards: Annotated[
        int | None,
        typer.Option(
            metavar="N",
            rich_help_panel=GAMES,
            help="The cards in the deck of random deals.",
        ),
    ] = None,
    discarded: Annotated[
        int | None,
        typer.Option(
            metavar="N",
            rich_help_panel=GAMES,
            help="The cards of random deals that are not dealt.",
        ),
    ] = None,
    deal: Annotated[
        str | None,
        typer.Option(
            metavar="FILE",
            rich_help_panel=GAMES,
            help="JSON file with the deal of all the games, or - for random deals.",
        ),
    ] = None,
    rounds: Annotated[
        int | None,
        typer.Option(
            "-r",
            "--rounds",
            min=1,
            metavar="R",
            rich_help_panel=GAMES,
            help=(
                "The rounds each pair of players plays on each deal; in each "
                "round, each player moves first once."
            ),
        ),
    ] = None,
    seed: Annotated[
        str | None,
        typer.Option(
            metavar="N",
            rich_help_panel=GAMES,
            help="The seed of the random deals, or none for a different pool each run.",
        ),
    ] = None,
    timeout_load: Annotated[
        float | None,
        typer.Option(
            metavar="SECONDS",
            rich_help_panel=GAMES,
            help="The time to load a player, __init__ included.",
        ),
    ] = None,
    timeout_game_start: Annotated[
        float | None,
        typer.Option(
            metavar="SECONDS", rich_help_panel=GAMES, help="The time of game_start."
        ),
    ] = None,
    timeout_play: Annotated[
        float | None,
        typer.Option(
            metavar="SECONDS", rich_help_panel=GAMES, help="The time of each move."
        ),
    ] = None,
    memory_limit: Annotated[
        str | None,
        typer.Option(
            metavar="GIB",
            rich_help_panel=GAMES,
            help="The memory of each player, or none for no limit.",
        ),
    ] = None,
    cpus: Annotated[
        str | None,
        typer.Option(
            metavar="N",
            rich_help_panel=GAMES,
            help="The CPUs of each player, or none for no limit.",
        ),
    ] = None,
    debug: Annotated[
        bool | None,
        typer.Option(
            "--debug/--no-debug",
            rich_help_panel=GAMES,
            help="Show the players the hidden cards.",
        ),
    ] = None,
) -> None:
    """Adds a deal to the pool, with the options of the games."""
    with _errors_reported():
        options = read_options(
            options_file,
            num_cards=num_cards,
            discarded=discarded,
            deal=deal,
            rounds=rounds,
            seed=seed,
            timeout_load=timeout_load,
            timeout_game_start=timeout_game_start,
            timeout_play=timeout_play,
            memory_limit=memory_limit,
            cpus=cpus,
            debug=debug,
        )
        warn_if_random(options)
        prepare_deal(options, 1, ctx.obj)


# The number of matches in parallel, an option of qualify and play
Jobs = Annotated[
    int | None,
    typer.Option(
        "-j",
        "--jobs",
        min=1,
        metavar="N",
        show_default="as many as the CPUs allow",
        help="The matches to run in parallel.",
    ),
]


@app.command("qualify")
def qualify_command(
    ctx: typer.Context,
    submissions: Annotated[
        Path, typer.Argument(help="The directory of the submissions.")
    ] = DEFAULT_SUBMISSIONS,
    jobs: Jobs = None,
    qualifier: Annotated[
        Path,
        typer.Option("-g", "--qualifier", metavar="FILE", help="The player to beat."),
    ] = DEFAULT_SUBMISSIONS / DEFAULT_QUALIFIER / PLAYER_FILE,
    everyone: Annotated[
        bool,
        typer.Option(
            "-a",
            "--all",
            help=(
                "Let all the submissions that can be loaded run, whatever their "
                "score, the player to beat included, which also plays against "
                "itself."
            ),
        ),
    ] = False,
) -> None:
    """Plays each submission against the qualifier, and lists who can run."""
    _warn_if_not_linux()
    with _errors_reported():
        qualify(submissions, ctx.obj, qualifier, jobs, everyone=everyone)


@app.command("play")
def play_command(ctx: typer.Context, jobs: Jobs = None) -> None:
    """Plays all the matches between the competitors."""
    _warn_if_not_linux()
    with _errors_reported():
        play(ctx.obj, jobs)


@app.command("rank")
def rank_command(ctx: typer.Context) -> None:
    """Prints the ranking."""
    with _errors_reported():
        rank(ctx.obj)


def _warn_if_not_linux() -> None:
    """Warns that the limits of the players are not enforced."""
    if sys.platform != "linux":
        logger.warning(
            "The memory and CPU limits are enforced only on Linux, not on %s",
            sys.platform,
        )


@contextmanager
def _errors_reported() -> Iterator[None]:
    """Reports an error of the files or of the options, and exits."""
    try:
        yield
    except (OSError, TypeError, ValueError) as problem:
        logger.error("%s", problem)
        raise typer.Exit(code=1) from problem


def read_options(path: Path | None = None, **given: object) -> Options:
    """Reads the options file, then applies the options of the command line.

    `given` holds the options of the games of the command line, by name, such
    as `num_cards` or `timeout_play`; `None` stands for an option not given.
    `seed`, `memory_limit` and `cpus` are text, a number or `none`; `deal` is
    the name of a JSON file, or `-` for random deals.
    """

    options = load_options(path)
    given = {key: value for key, value in given.items() if value is not None}
    changes = {
        key: given[key]
        for key in ("num_cards", "discarded", "rounds", "debug")
        if key in given
    }
    for key in ("seed", "memory_limit", "cpus"):
        if key in given:
            changes[key] = _number_or_none(str(given[key]))
    if "deal" in given:
        changes["deal"] = None if given["deal"] == "-" else Deal.load(given["deal"])
    if changes.get("deal", options.deal) is not None and (
        "num_cards" in changes or "discarded" in changes
    ):
        raise ValueError(
            "--num-cards and --discarded set the size of random deals, but there "
            "is a fixed deal: add --deal - for random deals"
        )
    timeouts = {
        timeout.name: given[f"timeout_{timeout.name}"]
        for timeout in fields(Timeouts)
        if f"timeout_{timeout.name}" in given
    }
    if timeouts:
        changes["timeouts"] = replace(options.timeouts, **timeouts)
    return replace(options, **changes)


def _number_or_none(text: str) -> int | float | None:
    """Converts a value of the command line: a number, or `none`."""
    if text.lower() == "none":
        return None
    try:
        return int(text)
    except ValueError:
        return float(text)


if __name__ == "__main__":
    app()
