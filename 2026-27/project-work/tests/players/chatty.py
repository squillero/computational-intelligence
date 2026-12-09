# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""A test player that plays its smallest card, and writes about each move."""

import os
import sys

import sweepstone

print("chatty: loaded")


class Player(sweepstone.Player):
    NAME = "Chatty"
    AUTHOR = "Test"
    POLITO_ID = "s000000"

    def game_start(self, status: sweepstone.Status) -> None:
        pass

    def play(self, status: sweepstone.Status) -> int:
        card = min(status.hand)
        print(f"chatty: stdout {card}")
        print(f"chatty: stderr {card}", file=sys.stderr)
        # As compiled code would, past `sys.stderr`
        os.write(2, f"chatty: file descriptor {card}\n".encode())
        # Without its end: shown when the output is flushed, at the exit
        sys.stdout.write("chatty: unfinished")
        return card
