# Sneezy

- **Author:** Giovanni Squillero
- **Date:** 2026-12-10

## Strategy

One of the seven dwarves, each failing in a way of its own, to show how the framework copes with broken submissions. When it plays at all, it plays the smallest card in its hand.

## How It Fails

**Crash in game_start.** It averages the cards on the table in `game_start`, when the table is still empty: `ZeroDivisionError`, before its first move. It forfeits every game, and its opponent scores the cards it has captured so far: none.
