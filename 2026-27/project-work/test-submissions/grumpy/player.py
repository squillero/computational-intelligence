# Author: Cinderella
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Grumpy crashes in the middle of a game.

It plays its third smallest card, never checking that it has three: when
fewer are left in its hand, IndexError.
"""

import sweepstone


class Player(sweepstone.Player):
    NAME = "Grumpy"
    AUTHOR = "Giovanni Squillero"
    POLITO_ID = "d3584"

    def __init__(self) -> None:
        super().__init__()

    def game_start(self, status: sweepstone.Status) -> None:
        pass

    def play(self, status: sweepstone.Status) -> int:
        return sorted(status.hand)[2]
