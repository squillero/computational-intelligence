# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""What all the tests share."""

import logging
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def keep_the_level_of_the_messages() -> Iterator[None]:
    """Restores the level of the sweepstone logger, which -v and -q change."""
    logger = logging.getLogger("sweepstone")
    level = logger.level
    yield
    logger.setLevel(level)
