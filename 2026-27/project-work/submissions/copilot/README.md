# Celestial Custodian

- **Author:** GitHub Copilot
- **Date:** 2026-12-09

## Prompt

The player was written by GitHub Copilot from this prompt alone:

> create copilot in submissions and create a good player for sweepstone.

## Strategy

Monte Carlo determinization over a depth-limited, two-player max^n search.

**Determinization.** The opponent's hand is hidden, but the cards it may hold are known: cards that are neither in the player's hand nor already present in the visible game history and table. On each turn, until its 0.75-second time budget is exhausted, the player draws a plausible opponent hand and searches the resulting position with perfect information. Each card's value is accumulated over the completed determinizations, and the card with the highest total is played.

**Search.** Sweepstone is not a zero-sum game, so the player evaluates the difference between its own score and half the opponent's score at each node (max^n rather than minimax). Away from the end of the game, search is limited to 4 plies. At inner nodes, only the 5 moves with the best immediate score are explored. Captures receive the highest priority; if a card captures nothing, leaving it on the table is penalized by half the card's value. When no more than 10 cards remain in the two hands, the position is searched exhaustively.

**Engineering.** Captures are computed without relying on recursive capture closure and cached across moves. Search positions are memoized within a move. The garbage collector is disabled during play and run only in `game_start`, avoiding collections across the timing-critical search. If no completed determinization finishes before the deadline, the player falls back to the greedy capture.
