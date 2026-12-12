# Grumpy

- **Author:** Giovanni Squillero
- **Date:** 2026-12-10

## Strategy

One of the seven dwarves, each failing in a way of its own, to show how the framework copes with broken submissions. When it plays at all, it plays the smallest card in its hand.

## How It Fails

**Crash during the game.** It plays its third smallest card, without checking that it has three: when fewer are left in its hand, `IndexError`. It forfeits the game in the middle, after some moves.
