# Bartleby the Scrivener

- **Author:** Prompton Tron and Recursive Copier
- **Date:** 2026-12-09

## Strategy

Minimax with alpha-beta pruning, deepened one ply at a time.

**Model of the opponent.** The opponent's hand is hidden, so Bartleby assumes the worst: the opponent holds every card that is neither in Bartleby's hand nor already played, the discarded cards included, and it may play any of them. It still plays only as many cards as it really has left. With no discarded cards, the model is exact.

**Search.** The game is treated as zero-sum: the value of a position is the difference between the points Bartleby captures from there on and those the opponent captures. At each node, the moves are explored in order of their immediate capture, the best first; at the root, in the order found by the previous depth. The search goes one ply deeper at a time, and stops when the CPU time spent on the move reaches 1.5 s, or when the whole game has been searched. Bartleby plays the best card of the deepest search completed, or a better one found by the interrupted search.
