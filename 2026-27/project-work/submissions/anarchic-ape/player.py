# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

from random import choice

from icecream import ic

import sweepstone


class Player(sweepstone.Player):
    NAME = "Chaos Monkey"
    AUTHOR = "Giovanni Squillero"
    POLITO_ID = "d3584"

    def __init__(self) -> None:
        super().__init__()

    def game_start(self, status: sweepstone.Status) -> None:
        ic()

    def play(self, status: sweepstone.Status) -> int:
        r"""Plays a random card."""

        card = choice(list(status.hand))
        return card
