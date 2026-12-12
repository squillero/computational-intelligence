# Sleepy

- **Author:** Giovanni Squillero
- **Date:** 2026-12-10

## Strategy

One of the seven dwarves: five of them, each failing in a way of its own, show how the framework copes with broken submissions; Doc and Grumpy play well. When it plays at all, it plays the smallest card in its hand.

## How It Fails

**Timeout.** He sleeps for an hour on his first move. The framework stops waiting at the time limit, and kills his process: he forfeits that game, and all the following games of the match, as his process is gone.
