# Happy

- **Author:** Giovanni Squillero
- **Date:** 2026-12-10

## Strategy

One of the seven dwarves, each failing in a way of its own, to show how the framework copes with broken submissions. When it plays at all, it plays the smallest card in its hand.

## How It Fails

**The process dies.** A `sys.exit()` left from debugging ends his process on his second move: `SystemExit` is not an `Exception`, so the framework can't catch it. He forfeits that game, and all the following games of the match.
