# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""The interface between the framework and the students' algorithms."""

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

__all__ = ["Move", "Player", "Status"]

# A move is the card played
type Move = int


@dataclass
class Status:
    """The game seen from one player's side.

    Each player gets a fresh copy: changing it has no effect on the game.
    """

    table: set[int]
    hand: set[int]
    history: list[int]
    captured: set[int]
    deck: dict[int, int]
    # Debug only: all `None` in the competition
    discarded: set[int] | None
    opponent_hand: set[int] | None
    opponent_captured: set[int] | None


# The NAME of a player names the files of its results, so it must be a valid
# file name everywhere: up to 64 ASCII letters, digits, spaces, and . _ + - ( ),
# starting with a letter or a digit, and not ending with a space or a dot
_VALID_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 ._+()-]{0,62}[A-Za-z0-9_+()-])?")


class Player(ABC):
    """The base class of the students' player."""

    NAME: str = "Unknown Soldier"
    AUTHOR: str = ""
    POLITO_ID: str = ""

    def __init__(self) -> None:
        if not (isinstance(self.NAME, str) and _VALID_NAME.fullmatch(self.NAME)):
            raise ValueError(
                f"Invalid NAME {self.NAME!r}: use up to 64 letters, digits, spaces, "
                "and . _ + - ( ), starting with a letter or a digit, and not ending "
                "with a space or a dot"
            )
        self._initialized_by_framework = True

    @abstractmethod
    def game_start(self, status: Status) -> None:
        """Prepares the player for a new game."""

    @abstractmethod
    def play(self, status: Status) -> Move:
        """Returns the card to play, one of `status.hand`."""

    @abstractmethod
    def game_end(self, status: Status) -> None:
        """Lets the player see the final state of the game."""
