# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.


import forge
from icecream import ic

import sweepstone


class Player(sweepstone.Player):
    NAME = "Sequential Hammer"
    AUTHOR = "Giovanni Squillero"
    POLITO_ID = "d3584"

    def __init__(self) -> None:
        super().__init__()
        assert forge.FORGE == 42

    def game_start(self, status: sweepstone.Status) -> None:
        ic()

    def play(self, status: sweepstone.Status) -> int:
        r"""Plays a random card."""

        # import time
        # time.sleep(200)
        return min(status.hand)
