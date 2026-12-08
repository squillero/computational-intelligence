# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions — see the license for details.


import logging

from rich.logging import RichHandler


def _make_logger(level: logging._Level | str) -> logging.Logger:
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="%X",
        handlers=[RichHandler(rich_tracebacks=True, markup=True)],
        force=True,
    )
    return logging.getLogger("sweepstone")


sweepstone_logger = _make_logger("INFO")
