# SWEEPSTONE COMPETITION

*Sweepstone* is a simple two-player, non-zero-sum card game designed for the Computational Intelligence course at Politecnico di Torino.

The documentation is in six parts:

- [docs/rules.md](docs/rules.md): the rules of the game, with an example and the values of the cards.
- [docs/tournament.md](docs/tournament.md): the competition, the machine it runs on, and how the project work is scored.
- [docs/package.md](docs/package.md): how to write a player, what it may use of the `sweepstone` package, and how to run the competition.
- [docs/sweepstone-cup.md](docs/sweepstone-cup.md): the commands of `sweepstone-cup.py`, which runs the competition, and all their options.
- [docs/greedor.md](docs/greedor.md): *Greedor the Collector*, an example player, and the one to beat.
- [docs/submission.md](docs/submission.md): what to do, step by step, to submit a player, and how to work in a team.

## Getting Started

In short (the details are in [docs/submission.md](docs/submission.md)):

1. Write your player in the directory `sweepstone` of your course repository, in `player.py` (to test it, link the directory as `submissions/<github-handle>`; the instructors will copy it there for the competition): a class named `Player`, derived from `sweepstone.Player` (see [docs/package.md](docs/package.md)). *Greedor the Collector*, in `submissions/squillero/player.py`, is an example (see [docs/greedor.md](docs/greedor.md)).
2. Check it against *Greedor the Collector*: after writing the configuration and the deals, once, with `init` and `prepare-deal`, `uv run sweepstone-cup.py qualify` plays each submission in `submissions/` against it and lists those that qualify (see [docs/submission.md](docs/submission.md#3-check-the-player)). A player that does not beat it is excluded from the competition (see [docs/tournament.md](docs/tournament.md)).
3. Commit and push the directory `sweepstone` of your course repository before the deadline.
