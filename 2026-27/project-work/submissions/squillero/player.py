# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions — see the license for details.


from icecream import ic

import sweepstone


class Player(sweepstone.Player):
    NAME = "Greedor the Collector"
    AUTHOR = "Giovanni Squillero"
    POLITO_ID = "d3584"

    def __init__(self) -> None:
        super().__init__()

    def game_end(self, status: sweepstone.Status) -> None:
        ic()

    def game_start(self, status: sweepstone.Status) -> None:
        ic()

    def play(self, status: sweepstone.Status) -> int:
        """Plays the smallest card that yields the highest-value capture."""

        points = {
            card: (
                sum(
                    status.deck[c]
                    for c in sweepstone.determine_capture(status.table, card)
                ),
                -card,
            )
            for card in status.hand
        }
        return max(points, key=lambda k: points[k])
