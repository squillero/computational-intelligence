# Greedor the Collector

- **Author:** Giovanni Squillero
- **Date:** 2026-12-08

## Strategy

A one-ply greedy player. For each card in its hand, it computes the points of the capture the card would make on the current table (the value of the captured cards, as given by `sweepstone.determine_capture`), and plays the card yielding the highest-value capture. Ties are broken by playing the smallest card, so that the larger ones are kept for later. It does not look ahead, and does not model the opponent.

Greedor is the qualifier of the competition: a submission must beat it to compete.
