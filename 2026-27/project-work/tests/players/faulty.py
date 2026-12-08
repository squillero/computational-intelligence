# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""A test player that fails as the first card in its hand says.

On its first move, with 1 in its hand it raises an exception, with 2 it
crashes its process, and with 3 it replies just after the time limit of the
tests (0.3 s). On any other move, it plays its smallest card.
"""

import os
import time

import sweepstone


class Player(sweepstone.Player):
    NAME = "Faulty"
    AUTHOR = "Test"
    POLITO_ID = "s000000"

    def __init__(self) -> None:
        super().__init__()
        self.num_moves = 0

    def game_start(self, status: sweepstone.Status) -> None:
        pass

    def play(self, status: sweepstone.Status) -> int:
        self.num_moves += 1
        if self.num_moves == 1:
            if 1 in status.hand:
                raise ValueError("faulty on purpose")
            if 2 in status.hand:
                os._exit(1)
            if 3 in status.hand:
                time.sleep(0.35)
        return min(status.hand)

    def game_end(self, status: sweepstone.Status) -> None:
        pass
