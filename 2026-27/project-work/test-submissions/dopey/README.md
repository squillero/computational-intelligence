# Dopey

- **Author:** Giovanni Squillero
- **Date:** 2026-12-10

## Strategy

One of the seven dwarves, each failing in a way of its own, to show how the framework copes with broken submissions. When it plays at all, it plays the smallest card in its hand.

## How It Fails

**Can't be loaded.** A typo in an import, `import sweepstones`, raises `ModuleNotFoundError` while the submission is loaded: `qualify` rejects it, and it never plays.
