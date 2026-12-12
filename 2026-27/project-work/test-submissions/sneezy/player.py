# Author: Cinderella
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Sneezy crashes in `game_start`, before its first move, in every game.

It averages the cards on the table, which is empty when a game starts:
ZeroDivisionError.
"""

import sweepstone


class Player(sweepstone.Player):
    NAME = "Sneezy"
    AUTHOR = "Giovanni Squillero"
    POLITO_ID = "d3584"

    def __init__(self) -> None:
        super().__init__()
        self.average = 0.0

    def game_start(self, status: sweepstone.Status) -> None:
        self.average = sum(status.table) / len(status.table)

    def play(self, status: sweepstone.Status) -> int:
        return min(status.hand)
