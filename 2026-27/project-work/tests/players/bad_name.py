# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""A test player whose NAME is not a valid file name, that the framework rejects."""

import sweepstone


class Player(sweepstone.Player):
    NAME = "Smallest/Largest"
    AUTHOR = "Test"
    POLITO_ID = "s000000"

    def __init__(self) -> None:
        super().__init__()
        self.num_games = 0

    def game_start(self, status: sweepstone.Status) -> None:
        self.num_games += 1

    def play(self, status: sweepstone.Status) -> int:
        return min(status.hand)

    def game_end(self, status: sweepstone.Status) -> None:
        pass
