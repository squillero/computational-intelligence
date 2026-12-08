# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""A test player that, asked for a move, stays idle forever."""

import threading

import sweepstone


class Player(sweepstone.Player):
    NAME = "Idle Forever"
    AUTHOR = "Test"
    POLITO_ID = "s000000"

    def __init__(self) -> None:
        super().__init__()

    def game_start(self, status: sweepstone.Status) -> None:
        pass

    def play(self, status: sweepstone.Status) -> int:
        # Waits for an event that never happens, without using the CPU
        threading.Event().wait()
        return min(status.hand)

    def game_end(self, status: sweepstone.Status) -> None:
        pass
