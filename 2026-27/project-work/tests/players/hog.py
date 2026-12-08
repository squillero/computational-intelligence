# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""A test player that tries to grab 4 GiB of memory on its first move."""

import sweepstone


class Player(sweepstone.Player):
    NAME = "Memory Hog"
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
            self.hoard = bytearray(4 * 2**30)
        return min(status.hand)

    def game_end(self, status: sweepstone.Status) -> None:
        pass
