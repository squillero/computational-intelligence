# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Sweepstone, and the framework that runs its competition.

The package exports only what the player may use:

- `Player`, the base class of a player;
- `Status`, the game seen from one player's side;
- `Move`, the type of a move (the card played);
- `determine_capture(table, card)`, the cards a card would capture.

The value of each card is in `Status.deck`.

Everything else is the framework, in modules whose names start with `_`:
players must not use it. A game involves four components:

- `_game_manager.GameManager` owns the `GlobalStatus` and enforces the rules
  (`_game_manager.card_value` gives the value of each card in the deck).
  On each turn it sends the `GlobalStatus` to the `MatchRunner`, and applies
  the move it gets back.
- `_match_runner.MatchRunner` spawns two `AgentHost` processes, one for each
  side. It turns the `GlobalStatus` into the `Status` seen by one player,
  forwards it to that player's `AgentHost`, and enforces the time limits,
  killing an `AgentHost` that does not reply in time.
- `_agent_host.AgentHost` limits its process's memory and CPUs, creates the
  students' `Player`, calls it, and returns the `Move` together with the
  `Stats` of the call, such as the elapsed time.
- The `Player` is the student's algorithm.

The `Options` of the games (deck, deal, limits, debug) are in `_options`.
"""

from .game import determine_capture
from .player import Move, Player, Status

__all__ = ["Move", "Player", "Status", "determine_capture"]
