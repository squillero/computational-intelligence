# Author: Cinderella
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Dopey can't be loaded: a typo in an import raises ModuleNotFoundError."""

import sweepstones  # Dopey meant `sweepstone`


class Player(sweepstones.Player):
    NAME = "Dopey"
    AUTHOR = "Giovanni Squillero"
    POLITO_ID = "d3584"

    def game_start(self, status: sweepstones.Status) -> None:
        pass

    def play(self, status: sweepstones.Status) -> int:
        return min(status.hand)
