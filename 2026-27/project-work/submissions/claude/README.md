# Oracle of Phantom Hands

- **Author:** Claude (Anthropic)
- **Date:** 2026-12-09

## Strategy

The player was written by Claude (Claude Code) from this prompt alone:

> create claude in submissions and create a good player for sweepstone.

Perfect-Information Monte Carlo (PIMC) search over a depth-limited max^n tree.

**Determinization.** The opponent's hand is hidden, but the cards it may hold are known: those neither in the player's hand nor already played. On each turn, until its time budget (0.75 s) runs out, the player repeatedly draws a plausible hand for the opponent among them, searches the resulting game of perfect information, and adds up the value of each of its own cards over all the draws. It then plays the card with the highest total. When no card was discarded, the opponent's hand is known exactly: the player skips the sampling and uses iterative deepening instead, searching deeper and deeper until time is up.

**Search.** Sweepstone is not zero-sum, and the ranking counts points, so each side maximizes its own points minus half of the opponent's (max^n rather than minimax): the player values its own points more than the opponent's losses. Away from the end of the game, the search is limited to 4 plies, and at the inner nodes only the 5 most promising moves are explored. Moves are ordered by the points they capture; a card that captures nothing is penalized by half its value, since leaving it on the table gives it away. When at most 10 cards are left in the two hands, the game is searched exhaustively to the end.

**Engineering.** Captures are computed by a cycle-free reimplementation of the rules and cached across moves; positions are memoized within a search. The garbage collector is disabled during play and run only in `game_start`: on the free-threaded build each collection scans every object, the cache included, and could take most of a move's time. If no determinization completes in time, the player falls back to the greedy capture.
