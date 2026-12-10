# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.


import logging
import zlib
from collections.abc import Iterable

from rich.console import ConsoleRenderable
from rich.logging import RichHandler
from rich.text import Text

# The colors of the NAMEs above the lines of the players, bright enough for
# dark and light terminals; each player gets one from its NAME
PLAYER_COLORS = (
    "bright_cyan",
    "bright_magenta",
    "spring_green1",
    "orange1",
    "deep_sky_blue1",
    "gold1",
    "hot_pink",
    "medium_purple1",
    "chartreuse1",
    "turquoise2",
)


class _Handler(RichHandler):
    """A RichHandler that shows a record's `rich_text`, if it has one.

    The text is shown as it is, without markup or highlighting: the lines of
    the players keep their own colors, and their brackets.
    """

    def render_message(
        self, record: logging.LogRecord, message: str
    ) -> ConsoleRenderable:
        text = getattr(record, "rich_text", None)
        return text if text is not None else super().render_message(record, message)


def _make_logger(level: logging._Level | str) -> logging.Logger:
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="%X",
        handlers=[_Handler(rich_tracebacks=True, markup=True)],
        force=True,
    )
    return logging.getLogger("sweepstone")


def log_player_output(name: str, lines: Iterable[str]) -> None:
    """Logs lines written by a player, at DEBUG, as one multi-line entry.

    The first line is `NAME's output:`, with NAME in its color; the lines of
    the player follow, one below the other, in their own colors.
    """

    lines = list(lines)
    color = PLAYER_COLORS[zlib.crc32(name.encode()) % len(PLAYER_COLORS)]
    text = Text.assemble((name, f"bold {color}"), "'s output:")
    for line in lines:
        text.append("\n")
        text.append_text(Text.from_ansi(line))
    sweepstone_logger.debug(
        "%s's output:\n%s", name, "\n".join(lines), extra={"rich_text": text}
    )


sweepstone_logger = _make_logger("INFO")
