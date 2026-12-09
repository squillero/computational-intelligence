# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions — see the license for details.


import logging
import zlib

import rich
from rich.logging import RichHandler
from rich.text import Text

# The colors of the NAMEs before the lines of the players, bright enough for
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


def _make_logger(level: logging._Level | str) -> logging.Logger:
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="%X",
        handlers=[RichHandler(rich_tracebacks=True, markup=True)],
        force=True,
    )
    return logging.getLogger("sweepstone")


def show_player_line(name: str, line: str) -> None:
    """Prints a line written by a player, after its NAME in its color."""
    color = PLAYER_COLORS[zlib.crc32(name.encode()) % len(PLAYER_COLORS)]
    text = Text.assemble((name, f"bold {color}"), ("> ", color))
    text.append_text(Text.from_ansi(line))
    rich.get_console().print(text, soft_wrap=True, highlight=False)


sweepstone_logger = _make_logger("INFO")
