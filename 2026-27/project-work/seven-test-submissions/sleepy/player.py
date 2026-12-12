# Author: Cinderella
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Sleepy falls asleep on his first move, and never wakes up: a timeout."""

import time

import sweepstone


class Player(sweepstone.Player):
    NAME = "Sleepy"
    AUTHOR = "Giovanni Squillero"
    POLITO_ID = "d3584"

    def __init__(self) -> None:
        super().__init__()

    def game_start(self, status: sweepstone.Status) -> None:
        pass

    def play(self, status: sweepstone.Status) -> int:
        # Far beyond any time limit: the framework stops waiting, and kills him
        time.sleep(3600)
        return min(status.hand)
