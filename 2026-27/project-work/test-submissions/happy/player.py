# Author: Cinderella
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Happy leaves the game on his second move: a forgotten `sys.exit()`.

`SystemExit` is not an `Exception`: it ends the process of the player, which
loses all the games after it too.
"""

import sys

import sweepstone


class Player(sweepstone.Player):
    NAME = "Happy"
    AUTHOR = "Giovanni Squillero"
    POLITO_ID = "d3584"

    def __init__(self) -> None:
        super().__init__()
        self.moves = 0

    def game_start(self, status: sweepstone.Status) -> None:
        self.moves = 0

    def play(self, status: sweepstone.Status) -> int:
        self.moves += 1
        if self.moves == 2:
            # Left from debugging: stop after the first move
            sys.exit()
        return min(status.hand)
