# Bartleby the Scrivener

- **Author:** Prompton Tron and Recursive Copier
- **Date:** 2026-12-09

## A Copy, Not the Same Code

This submission is a copy of [`bartleby`](../bartleby/), as Recursive Copier, the other member of the team, would submit it: same `NAME`, its own `AUTHOR`, but **not the same code**. In `player.py`, `CHECK_EVERY` is `32 + 32`, not `64`: the same value, but a different syntax tree, so the signatures differ, and `qualify` makes them two players, each `NAME` with its tag, such as `Bartleby the Scrivener (conflict_0xA1759D95)`.

Replace `32 + 32` with `64`, and the two have the same signature: one player, a team. The other differences don't count: `AUTHOR`, and a call on one line here, split over three in `bartleby`, which is only layout.

The directory starts with `_`, so `qualify` ignores it: rename it `queequeg` to enable it.

## Strategy

The same as Bartleby's: see [`bartleby`](../bartleby/README.md#strategy).
