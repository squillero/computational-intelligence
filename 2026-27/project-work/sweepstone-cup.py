# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Runs the Sweepstone competition in four steps, as docs/tournament.md says.

Each step reads the configuration, sweepstone.json or the file given with -c:
the directories, the NAME of the player to beat, and the options of the
games. `init`, before them, writes it, to edit.

\b
  init          writes the configuration, with the defaults, a random seed,
                and the options given, if it does not exist yet
  prepare-deal  adds a deal of the size given to the pool (deals/000/deal.json,
                then deals/001/deal.json, ...); run it once for each deal
  qualify       plays each submission against the player to beat, Greedor by
                default, on the first 5 deals, and writes the players, their
                submissions, and the competitors in deals/submissions.json;
                --force-qualify and --force-disqualify let a player in, or
                keep it out, whatever its score
  info          lists the players, by NAME, with their ids, their
                submissions, and who qualified, as deals/submissions.json
                holds them; --player shows a player, with all its games
  play          plays, on each deal, all the matches between the competitors,
                and writes their results in deals/D/results.json, by the
                signatures of the code of the players, not their NAMEs;
                --deal and --player choose some, and --force plays them again,
                or, alone, all of them
  rank          reads the results, and prints the ranking
  help          shows the help, or that of a command

-q shows only the warnings and the errors; -v also the progress; -vv, or
--debug, also every game, and what the players write, such as print and ic,
under the NAME of the player.

Every match, the qualifying ones too, is saved in deals/D/results.json, and
played only once: `qualify` and `play` skip the matches already played, and
play only the rounds a match lacks, if any. A match is known only by the
signatures of the code of its players: a player renamed keeps its games, and
one whose code changed plays its matches again. Run them again to go on after
an interruption.
`qualify` keeps the previous qualification renamed with the date and time.
"""

import secrets
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer
import typer.core
import typer.rich_utils

from sweepstone._competition import play, rank
from sweepstone._deals import (
    DEFAULT_QUALIFIER,
    DEFAULT_VERBOSITY,
    SETTINGS_FILE,
    VERBOSITIES,
    Settings,
    load_settings,
    prepare_deal,
    save_settings,
    warn_if_random,
)
from sweepstone._info import show_player, show_players, show_qualification
from sweepstone._logger import sweepstone_logger as logger
from sweepstone._options import Directories, Options
from sweepstone._qualification import Qualification, qualify

INIT_SEEDS = 2**32  # init draws its seed below it: random, but then fixed

# The levels of the messages, from the fewest, as the choices of an option
Verbosity = StrEnum("Verbosity", {level: level for level in VERBOSITIES})


@dataclass(frozen=True)
class CommonOptions:
    """The options of all the commands: -q, -v, -vv or --debug, and -c."""

    configuration: Path
    # The level of the messages given with -q, -v, -vv or --debug, if any
    verbosity: str | None


# The command line

HELP = "Runs the Sweepstone competition (see https://github.com/squillero/computational-intelligence/)"


OPTIONS = typer.rich_utils.OPTIONS_PANEL_TITLE
GAMES = "Options of the games"
COMMON = "Options of all the commands"


class _Command(typer.core.TyperCommand):
    """A command whose flags show no type, and whose -h is with -q, -v, -c.

    A flag, such as --force, takes no value, so its help shows none; typer
    would show `<bool>`. The options of all the commands come first in the
    help, then those of the command, then the others.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for param in self.params:
            if getattr(param, "is_flag", False) and param.metavar is None:
                param.metavar = ""
            # In a box of its own, as the others, and not first, as typer does
            if isinstance(param, typer.core.TyperOption):
                param.rich_help_panel = param.rich_help_panel or OPTIONS

    def format_help(self, ctx: typer.Context, formatter: Any) -> None:
        """Prints the help, with the boxes in the order of `get_params`."""
        # typer prints the box of OPTIONS_PANEL_TITLE before all the others:
        # with a title no option has, that box is empty, and not printed
        title = typer.rich_utils.OPTIONS_PANEL_TITLE
        typer.rich_utils.OPTIONS_PANEL_TITLE = f"{title} without a box"
        try:
            super().format_help(ctx, formatter)
        finally:
            typer.rich_utils.OPTIONS_PANEL_TITLE = title

    # The option is of the click bundled in typer, which is private
    def get_help_option(self, ctx: typer.Context) -> Any:
        option = super().get_help_option(ctx)
        if option is not None:
            option.metavar = ""
            option.rich_help_panel = COMMON
            option.help = "Show help for the specific command and exit."
        return option

    def get_params(self, ctx: typer.Context) -> list[Any]:
        """Returns the options of all the commands first, -h first among them."""
        common = [
            p for p in self.params if getattr(p, "rich_help_panel", None) == COMMON
        ]
        others = [p for p in self.params if p not in common]
        if (option := self.get_help_option(ctx)) is not None:
            common.insert(0, option)
        return [*common, *others]


class _Group(typer.core.TyperGroup):
    """The top level, whose help does not list -h and --help: no Options.

    Its help ends with the options of all the commands, as each command
    shows them.
    """

    def format_help(self, ctx: typer.Context, formatter: Any) -> None:
        super().format_help(ctx, formatter)
        show_common_options(ctx)

    # The option is of the click bundled in typer, which is private
    def get_help_option(self, ctx: typer.Context) -> Any:
        option = super().get_help_option(ctx)
        if option is not None:
            option.hidden = True
        return option


# -h, as --help, at the top level and, inherited, in each command
app = typer.Typer(
    cls=_Group,
    help=HELP,
    rich_markup_mode="rich",
    add_completion=False,
    no_args_is_help=True,
    context_settings={"help_option_names": ["-h", "--help"]},
)
# The options of more than one command; only -v, -q and -c have a short name
Verbose = Annotated[
    int,
    typer.Option(
        "-v",
        "--verbose",
        count=True,
        metavar="",
        show_default=False,
        rich_help_panel=COMMON,
        help="Show the progress; -vv is --debug.",
    ),
]
Debug = Annotated[
    bool,
    typer.Option(
        "--debug",
        metavar="",
        rich_help_panel=COMMON,
        help="Show the progress, every game, and what the players write.",
    ),
]
Quiet = Annotated[
    bool,
    typer.Option(
        "-q",
        "--quiet",
        metavar="",
        rich_help_panel=COMMON,
        help="Show only the warnings and the errors, whatever the configuration.",
    ),
]
Configuration = Annotated[
    Path,
    typer.Option(
        "-c",
        "--configuration",
        metavar="FILE",
        rich_help_panel=COMMON,
        help="The JSON file with the configuration.",
    ),
]
Seed = Annotated[
    str | None,
    typer.Option(
        metavar="N",
        rich_help_panel=GAMES,
        help="The seed of the random deals, or none for a different pool each run.",
    ),
]
DebugMode = Annotated[
    bool | None,
    typer.Option(
        "--debug-mode/--no-debug-mode",
        rich_help_panel=GAMES,
        help="Show the players the hidden cards.",
    ),
]
MaxTimeLoad = Annotated[
    float | None,
    typer.Option(
        metavar="SECONDS",
        help="Limit the time to load a player, __init__ included.",
    ),
]
MaxTimeGameStart = Annotated[
    float | None,
    typer.Option(
        metavar="SECONDS", help="Limit the time of game_start of each player."
    ),
]
MaxTimePlay = Annotated[
    float | None,
    typer.Option(metavar="SECONDS", help="Limit the time of each move of a player."),
]
MaxMemory = Annotated[
    str | None,
    typer.Option(
        metavar="GIB",
        help="Limit the memory of each player, or none for no limit.",
    ),
]
MaxCpu = Annotated[
    str | None,
    typer.Option(
        metavar="N",
        help="Limit the CPUs of each player, or none for no limit.",
    ),
]
Jobs = Annotated[
    int | None,
    typer.Option(
        min=1,
        metavar="N",
        show_default="as many as the CPUs allow",
        help="The matches to run in parallel.",
    ),
]


def show_common_options(ctx: typer.Context) -> None:
    """Prints the box of the options of all the commands, as each command does.

    The options are those of `info`, in their panel; `ctx` is that of
    the top level. The box is drawn by typer, with its private functions.
    """

    command = ctx.command.get_command(ctx, "info")
    command_ctx = typer.Context(command, info_name="info", parent=ctx)
    params = [
        param
        for param in command.get_params(command_ctx)
        if getattr(param, "rich_help_panel", None) == COMMON
    ]
    typer.rich_utils._print_options_panel(
        name=COMMON,
        params=params,
        ctx=command_ctx,
        markup_mode="rich",
        console=typer.rich_utils._get_rich_console(),
    )


def common_options(
    verbose: int, debug: bool, quiet: bool, configuration: Path
) -> CommonOptions:
    """Checks the options of all the commands, and sets the level of the messages.

    -q is WARNING, -v INFO, -vv or --debug DEBUG; without them, the level is
    `default_verbosity` of the configuration, set when `read_settings` reads
    it.
    """
    if quiet and (verbose or debug):
        raise typer.BadParameter("-q excludes -v, -vv and --debug", param_hint="-q")
    verbosity = None
    if debug:
        verbosity = "DEBUG"
    elif quiet or verbose:
        verbosity = VERBOSITIES[min(verbose, len(VERBOSITIES) - 1)]
    # Until the configuration is read
    logger.setLevel(verbosity or DEFAULT_VERBOSITY)
    return CommonOptions(configuration, verbosity)


def read_settings(common: CommonOptions) -> Settings:
    """Reads the configuration, and sets the level of the messages from it."""
    settings = load_settings(common.configuration)
    logger.setLevel(common.verbosity or settings.verbosity)
    return settings


@app.command("init", cls=_Command)
def init_command(
    deals: Annotated[
        Path | None,
        typer.Option(
            metavar="DIR",
            show_default=str(Directories().deals),
            help="The directory of the deals.",
        ),
    ] = None,
    submissions: Annotated[
        Path | None,
        typer.Option(
            metavar="DIR",
            show_default=str(Directories().submissions),
            help="The directory of the submissions.",
        ),
    ] = None,
    qualifier: Annotated[
        str | None,
        typer.Option(
            metavar="NAME",
            show_default=DEFAULT_QUALIFIER,
            help="The NAME of the player to beat, one of the submissions.",
        ),
    ] = None,
    default_verbosity: Annotated[
        Verbosity | None,
        typer.Option(
            case_sensitive=False,
            show_default=DEFAULT_VERBOSITY,
            help="The level of the messages without -q, -v, -vv or --debug.",
        ),
    ] = None,
    seed: Seed = None,
    default_rounds: Annotated[
        int | None,
        typer.Option(
            min=1,
            metavar="R",
            show_default=str(Options().rounds),
            rich_help_panel=GAMES,
            help="The rounds of the deals prepared without --rounds.",
        ),
    ] = None,
    debug_mode: DebugMode = None,
    max_time_load: MaxTimeLoad = None,
    max_time_game_start: MaxTimeGameStart = None,
    max_time_play: MaxTimePlay = None,
    max_memory: MaxMemory = None,
    max_cpu: MaxCpu = None,
    verbose: Verbose = 0,
    debug: Debug = False,
    quiet: Quiet = False,
    configuration: Configuration = SETTINGS_FILE,
) -> None:
    """Writes the configuration: the defaults, a random seed, and the options given."""
    common = common_options(verbose, debug, quiet, configuration)
    with _errors_reported():
        path = common.configuration
        if path.exists():
            raise FileExistsError(
                f"{path} already exists: edit it, or delete it to start again "
                "from the defaults"
            )
        options = read_options(
            Options(seed=secrets.randbelow(INIT_SEEDS)),
            seed=seed,
            rounds=default_rounds,
            debug=debug_mode,
            max_time_load=max_time_load,
            max_time_game_start=max_time_game_start,
            max_time_play=max_time_play,
            max_memory=max_memory,
            max_cpu=max_cpu,
        )
        changes = {"deals": deals, "submissions": submissions}
        changes = {name: value for name, value in changes.items() if value is not None}
        directories = replace(Directories(), **changes)
        qualifier = qualifier or DEFAULT_QUALIFIER
        verbosity = default_verbosity or DEFAULT_VERBOSITY
        save_settings(Settings(directories, qualifier, options, verbosity), path)
        logger.info("Wrote the configuration in %s", path)


@app.command("prepare-deal", cls=_Command)
def prepare_deal_command(
    num_cards: Annotated[
        int,
        typer.Option(metavar="N", help="The number of cards in the deck."),
    ],
    discarded: Annotated[
        int,
        typer.Option(metavar="N", help="The number of cards that are not dealt."),
    ],
    rounds: Annotated[
        int | None,
        typer.Option(
            min=1,
            metavar="R",
            show_default="default_rounds of the configuration",
            help=(
                "The rounds each pair of players plays on the deal; in each "
                "round, each player moves first once."
            ),
        ),
    ] = None,
    debug_mode: DebugMode = None,
    seed: Seed = None,
    verbose: Verbose = 0,
    debug: Debug = False,
    quiet: Quiet = False,
    configuration: Configuration = SETTINGS_FILE,
) -> None:
    """Adds a deal of the size given to the pool."""
    common = common_options(verbose, debug, quiet, configuration)
    with _errors_reported():
        settings = read_settings(common)
        options = read_options(
            settings.options, num_cards=num_cards, discarded=discarded, seed=seed
        )
        warn_if_random(options)
        prepare_deal(options, 1, settings.directories.deals, rounds, debug_mode)


@app.command("qualify", cls=_Command)
def qualify_command(
    everyone: Annotated[
        bool,
        typer.Option(
            "--no-qualifier",
            help=(
                "Let all the submissions that can be loaded run, whatever their "
                "score, the player to beat included."
            ),
        ),
    ] = False,
    force_qualify: Annotated[
        list[str] | None,
        typer.Option(
            "--force-qualify",
            metavar="PLAYER",
            show_default=False,
            help="Let PLAYER run, whatever its score; give it once for each player.",
        ),
    ] = None,
    force_disqualify: Annotated[
        list[str] | None,
        typer.Option(
            "--force-disqualify",
            metavar="PLAYER",
            show_default=False,
            help="Keep PLAYER out, whatever its score; give it once for each player.",
        ),
    ] = None,
    max_time_load: MaxTimeLoad = None,
    max_time_game_start: MaxTimeGameStart = None,
    max_time_play: MaxTimePlay = None,
    max_memory: MaxMemory = None,
    max_cpu: MaxCpu = None,
    jobs: Jobs = None,
    verbose: Verbose = 0,
    debug: Debug = False,
    quiet: Quiet = False,
    configuration: Configuration = SETTINGS_FILE,
) -> None:
    """Plays each submission against the player to beat, and lists who can run."""
    common = common_options(verbose, debug, quiet, configuration)
    _warn_if_not_linux()
    with _errors_reported():
        settings = read_settings(common)
        options = read_options(
            settings.options,
            max_time_load=max_time_load,
            max_time_game_start=max_time_game_start,
            max_time_play=max_time_play,
            max_memory=max_memory,
            max_cpu=max_cpu,
        )
        qualification = qualify(
            settings.directories,
            settings.qualifier,
            options,
            jobs,
            everyone,
            force_qualify or (),
            force_disqualify or (),
        )
        show_qualification(qualification)


@app.command("info", cls=_Command)
def info_command(
    player: Annotated[
        str | None,
        typer.Option(
            "--player",
            metavar="PLAYER",
            show_default=False,
            help=(
                "Show PLAYER, by id, NAME, or submission, with all its games "
                "and why it forfeited, instead of the list."
            ),
        ),
    ] = None,
    verbose: Verbose = 0,
    debug: Debug = False,
    quiet: Quiet = False,
    configuration: Configuration = SETTINGS_FILE,
) -> None:
    """Lists the players, with their ids, submissions, and who qualified."""
    common = common_options(verbose, debug, quiet, configuration)
    with _errors_reported():
        settings = read_settings(common)
        qualification = Qualification.load(settings.directories.deals)
        if player is None:
            show_players(qualification)
        else:
            show_player(settings.directories.deals, qualification, player)


@app.command("play", cls=_Command)
def play_command(
    deals: Annotated[
        list[str] | None,
        typer.Option(
            "--deal",
            metavar="D",
            show_default=False,
            help="Restrict the matches to those on deal D; give it more than once, or D,E,..., for more deals.",
        ),
    ] = None,
    players: Annotated[
        list[str] | None,
        typer.Option(
            "--player",
            metavar="PLAYER",
            show_default=False,
            help="Restrict the matches to those of the competitor PLAYER; give it twice to fix both players.",
        ),
    ] = None,
    force: Annotated[
        bool,
        typer.Option(
            "--force",
            help="Play the matches even if already played.",
        ),
    ] = False,
    max_time_load: MaxTimeLoad = None,
    max_time_game_start: MaxTimeGameStart = None,
    max_time_play: MaxTimePlay = None,
    max_memory: MaxMemory = None,
    max_cpu: MaxCpu = None,
    jobs: Jobs = None,
    verbose: Verbose = 0,
    debug: Debug = False,
    quiet: Quiet = False,
    configuration: Configuration = SETTINGS_FILE,
) -> None:
    """Plays all the matches between the competitors, or some of them."""
    common = common_options(verbose, debug, quiet, configuration)
    _warn_if_not_linux()
    with _errors_reported():
        settings = read_settings(common)
        options = read_options(
            settings.options,
            max_time_load=max_time_load,
            max_time_game_start=max_time_game_start,
            max_time_play=max_time_play,
            max_memory=max_memory,
            max_cpu=max_cpu,
        )
        play(
            settings.directories.deals,
            options,
            jobs,
            deals=deals or (),
            players=players or (),
            force=force,
        )


@app.command("rank", cls=_Command)
def rank_command(
    bar: Annotated[
        bool,
        typer.Option(
            "--bar",
            help="Draw the points of the players as a bar graph, not a table.",
        ),
    ] = False,
    deals: Annotated[
        list[str] | None,
        typer.Option(
            "--deal",
            metavar="D",
            show_default=False,
            help="Restrict the ranking to the games on deal D; give it more than once, or D,E,..., for more deals.",
        ),
    ] = None,
    players: Annotated[
        list[str] | None,
        typer.Option(
            "--player",
            metavar="PLAYER",
            show_default=False,
            help="Show the points of the competitor PLAYER on each deal, and its opponents', not the ranking; give it twice for those of the first against the second.",
        ),
    ] = None,
    verbose: Verbose = 0,
    debug: Debug = False,
    quiet: Quiet = False,
    configuration: Configuration = SETTINGS_FILE,
) -> None:
    """Prints the ranking."""
    common = common_options(verbose, debug, quiet, configuration)
    with _errors_reported():
        settings = read_settings(common)
        rank(
            settings.directories.deals,
            settings.options,
            bar=bar,
            deals=deals or (),
            players=players or (),
        )


@app.command("help", cls=_Command)
def help_command(
    ctx: typer.Context,
    command: Annotated[
        str | None,
        typer.Argument(metavar="COMMAND", help="The command to explain."),
    ] = None,
) -> None:
    """Shows this help."""
    group_ctx = ctx.parent
    if command is None:
        # The help of a typer command prints itself, with rich
        group_ctx.get_help()
        return
    group = group_ctx.command
    if (target := group.get_command(group_ctx, command)) is None:
        commands = ", ".join(group.list_commands(group_ctx))
        raise typer.BadParameter(
            f"No command {command!r}: use one of {commands}", param_hint="COMMAND"
        )
    target.get_help(typer.Context(target, info_name=command, parent=group_ctx))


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


def read_options(
    options: Options,
    *,
    num_cards: int | None = None,
    discarded: int | None = None,
    seed: str | None = None,
    rounds: int | None = None,
    debug: bool | None = None,
    max_time_load: float | None = None,
    max_time_game_start: float | None = None,
    max_time_play: float | None = None,
    max_memory: str | None = None,
    max_cpu: str | None = None,
) -> Options:
    """Applies the options of the command line to `options`.

    `None` stands for an option not given. `seed`, `max_memory` and
    `max_cpu` are text: a number, or `none`.
    """

    changes = {
        "num_cards": num_cards,
        "discarded": discarded,
        "rounds": rounds,
        "debug": debug,
    }
    changes = {key: value for key, value in changes.items() if value is not None}
    for key, text in (("seed", seed), ("memory_limit", max_memory), ("cpus", max_cpu)):
        if text is not None:
            changes[key] = _number_or_none(text)
    timeouts = {
        "load": max_time_load,
        "game_start": max_time_game_start,
        "play": max_time_play,
    }
    timeouts = {key: value for key, value in timeouts.items() if value is not None}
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
