# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""A test player that plays the number of CPUs it may run on (Linux only)."""

import os

import sweepstone


class Player(sweepstone.Player):
    NAME = "Pinned"
    AUTHOR = "Test"
    POLITO_ID = "s000000"

    def game_start(self, status: sweepstone.Status) -> None:
        pass

    def play(self, status: sweepstone.Status) -> int:
        return len(os.sched_getaffinity(0))

    def game_end(self, status: sweepstone.Status) -> None:
        pass
