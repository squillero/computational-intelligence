# Author: Cinderella
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Bashful is too shy to call `super().__init__()`: it is rejected at loading."""

import sweepstone


class Player(sweepstone.Player):
    NAME = "Bashful"
    AUTHOR = "Giovanni Squillero"
    POLITO_ID = "d3584"

    def __init__(self) -> None:
        # No super().__init__(): the framework refuses the player
        self.games = 0

    def game_start(self, status: sweepstone.Status) -> None:
        pass

    def play(self, status: sweepstone.Status) -> int:
        return min(status.hand)
