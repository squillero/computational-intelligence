# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""A test player that needs the hidden cards: it plays only in debug mode.

It plays the smallest card the opponent does not hold, and fails if it can't
see the opponent's hand.
"""

import sweepstone


class Player(sweepstone.Player):
    NAME = "Peeker"
    AUTHOR = "Test"
    POLITO_ID = "s000000"

    def __init__(self) -> None:
        super().__init__()

    def game_start(self, status: sweepstone.Status) -> None:
        pass

    def play(self, status: sweepstone.Status) -> int:
        if status.opponent_hand is None or status.discarded is None:
            raise ValueError("can't see the hidden cards")
        return min(status.hand - status.opponent_hand)

    def game_end(self, status: sweepstone.Status) -> None:
        pass
