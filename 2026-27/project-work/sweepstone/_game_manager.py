# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""The referee of Sweepstone, and the complete state of a game."""

from dataclasses import dataclass, field
from math import isqrt
from numbers import Integral
from typing import TYPE_CHECKING

from ._logger import sweepstone_logger as logger
from ._options import Deal
from .game import determine_capture

if TYPE_CHECKING:
    # Only for the annotations: the MatchRunner imports this module
    from ._match_runner import MatchRunner

__all__ = ["GameManager", "GlobalStatus", "card_value"]


def card_value(card: int) -> int:
    """Returns the points a card is worth.

    A card is worth its face value, doubled if it is a power of two (1 is not
    counted as one), and negated if it is prime.
    """

    assert card > 0
    value = card
    if card > 1 and card & (card - 1) == 0:
        value *= 2
    if card > 1 and all(card % n != 0 for n in range(2, isqrt(card) + 1)):
        value = -value
    return value


@dataclass(kw_only=True)
class GlobalStatus:
    """The complete state of a game, as only the GameManager sees it.

    `hand` and `captured` hold one set for each side, 0 and 1.
    """

    deck: dict[int, int]
    table: set[int]
    hand: tuple[set[int], set[int]]
    captured: tuple[set[int], set[int]]
    history: list[int]
    discarded: set[int]
    forfeited: set[int] = field(default_factory=set)
    # Why each side in `forfeited` forfeited
    reasons: dict[int, str] = field(default_factory=dict)

    @property
    def is_over(self) -> bool:
        """Whether each player has played all its cards."""
        return not self.hand[0] and not self.hand[1]

    def score(self, side: int) -> int:
        """Returns the points of the cards captured by `side`; 0 if it forfeited."""
        if side in self.forfeited:
            return 0
        return sum(self.deck[card] for card in self.captured[side])


class GameManager:
    """The referee: deals the cards, asks for the moves, and applies them.

    The GameManager owns the `GlobalStatus` of the game. On each turn it sends
    the status to the `MatchRunner`, which asks the player on the move for a
    card, and then applies the move to the status. Each game starts from a
    `Deal`, in which `player1` is the player that moves first.

    A player forfeits the game if its `game_start` or its move fails, or if
    the move is not a card in its hand. The game ends immediately: the
    forfeiting player scores 0, and the opponent scores the cards it has
    captured so far. If both players fail `game_start`, both forfeit.

    Parameters
    ----------
    runner : MatchRunner
        Runs the players of side 0 and side 1.

    Examples
    --------
    >>> options = load_settings().options  # from sweepstone.json
    >>> deal = replace(options, num_cards=20, discarded=4).make_deal(random.Random(42))
    >>> with MatchRunner(paths, options) as runner:
    ...     final_status = GameManager(runner).play_game(deal, first=0)
    """

    def __init__(self, runner: MatchRunner) -> None:
        self.runner = runner

    def play_game(self, deal: Deal, first: int) -> GlobalStatus:
        """Plays `deal`, `first` moving first; returns the final status."""

        status = self._deal(deal, first)
        names = self.runner.names
        failed = {side for side in (0, 1) if not self.runner.game_start(status, side)}
        if failed:
            self._forfeit(status, {side: self.runner.problems[side] for side in failed})

        side = first
        while not status.forfeited and not status.is_over:
            move = self.runner.request_move(status, side)
            if not _is_legal(status, side, move):
                if move is None:
                    reason = self.runner.problems[side]
                else:
                    logger.warning("%s: %r is not a card in hand", names[side], move)
                    reason = f"play(): {move!r} is not a card in hand"
                self._forfeit(status, {side: reason})
                break
            self._apply(status, side, int(move))
            side = 1 - side

        logger.debug(
            "%s %d - %d %s", names[0], status.score(0), status.score(1), names[1]
        )
        return status

    @staticmethod
    def _deal(deal: Deal, first: int) -> GlobalStatus:
        """Returns the status at the start of a game: `first` gets `player1`."""
        hand = [set(), set()]
        hand[first], hand[1 - first] = set(deal.player1), set(deal.player2)
        return GlobalStatus(
            deck={card: card_value(card) for card in sorted(deal.cards)},
            table=set(),
            hand=(hand[0], hand[1]),
            captured=(set(), set()),
            history=list(),
            discarded=set(deal.unused),
        )

    @staticmethod
    def _apply(status: GlobalStatus, side: int, card: int) -> None:
        """Plays `card` for `side`: captures, or leaves the card on the table."""
        status.hand[side].remove(card)
        status.history.append(card)
        if capture := determine_capture(status.table, card):
            status.table.difference_update(capture)
            status.captured[side].update(capture)
        else:
            status.table.add(card)

    def _forfeit(self, status: GlobalStatus, reasons: dict[int, str]) -> None:
        """Ends the game: the sides in `reasons` score 0, the cards stay.

        `reasons` tells why each side forfeits.
        """

        for side in reasons:
            logger.info("%s forfeits the game", self.runner.names[side])
        status.forfeited = set(reasons)
        status.reasons = dict(reasons)


def _is_legal(status: GlobalStatus, side: int, move: object) -> bool:
    """Whether `move` is a card in the hand of `side`."""
    # `bool` is an `Integral` too, but `True` is not a card
    is_card = isinstance(move, Integral) and not isinstance(move, bool)
    return is_card and move in status.hand[side]
