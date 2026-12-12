# Bashful

- **Author:** Giovanni Squillero
- **Date:** 2026-12-10

## Strategy

One of the seven dwarves, each failing in a way of its own, to show how the framework copes with broken submissions. When it plays at all, it plays the smallest card in its hand.

## How It Fails

**Missing initialization.** Its `__init__` never calls `super().__init__()`: the framework refuses the player when it loads it, and `qualify` rejects it.
