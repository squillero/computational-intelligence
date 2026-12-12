# Author: Cinderella
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Doc knows better: he plays the most valuable card of the deck, in hand or not.

The card is seldom in his hand, and never twice: an illegal move.
"""

import sweepstone


class Player(sweepstone.Player):
    NAME = "Doc"
    AUTHOR = "Giovanni Squillero"
    POLITO_ID = "d3584"

    def __init__(self) -> None:
        super().__init__()

    def game_start(self, status: sweepstone.Status) -> None:
        pass

    def play(self, status: sweepstone.Status) -> int:
        return max(status.deck, key=lambda card: status.deck[card])
