# Sweepstone: the Competition

## The Rules

The competition uses a pool of $N$ deals, the same for all the $n_p$ players submitted by the students. Each pair of players plays every deal for $R$ rounds, and in each round each player moves first once. That makes $2RN$ games for each pair, $2RN \binom{n_p}{2} = RN \, n_p (n_p - 1)$ games in total, and $2RN (n_p - 1)$ for each player.

- The rules of each game are those of [rules.md](rules.md).
- In the competition's deals, the number of cards in the deck, $C$, varies from 10 to 100, and the number of discarded cards from 0 to 50% of the deck. Deals similar, but not exactly equal, to these will be specified soon.
- Each move has a time limit of 2 seconds on the competition machine (see below); `game_start` has 10 seconds; loading the submission, `__init__` included, has 30 seconds. All limits are wall-clock time.
- Matches are run in parallel, so no persistence is possible: a player can't carry anything from one match to another, for example through a file.
- A player **forfeits** a game in case of:
  - *timeout*: it exceeds a time limit, or stops responding;
  - *illegal move*: it plays a card that is not in its hand;
  - *crash*: it raises an exception, or its process dies.

### The Machine

The competition runs on a Dell PowerEdge T640 server:

- CPU: Intel Xeon Gold 6140, 36 logical CPUs, 2.3 GHz (up to 3.7 GHz in turbo mode);
- RAM: 125 GiB;
- GPU: none usable for computation (no CUDA).

Times are measured on this machine, which may be slower than a recent laptop on a single core: **leave some margin**.

The players run on the free-threaded build of Python 3.14 (`3.14t`, without the global interpreter lock, or GIL), in the environment of the course (`pyproject.toml` in the parent directory of `project-work`). Test your submission there: a package with C extensions that has no free-threaded build can't be installed, or may turn the GIL back on.

Each player's process runs on one CPU, not shared with the opponent or with the other matches: the framework sets the CPU affinity of the process when it starts. Any threads or child processes the player starts run on that same CPU, so they bring no speed-up; libraries such as NumPy are set to use a single thread. Changing the CPU affinity of the process is not allowed.

Each player's process may allocate up to 8 GiB of memory. Beyond that, allocations fail, and the player gets a `MemoryError`, which loses the game like any other exception. The limit counts the memory the process reserves, which can be more than it uses: for example, each thread reserves memory for its stack.

## Scoring the Project Work

The ranking is by score, and all the players are scored on exactly the same deals:

- If a player forfeits a game, the deal of that game is removed from the pool: nobody scores the games played on it.
- If a player forfeits twice, the player is removed from the competition. The deals that were removed because of its forfeits are valid again, unless another player forfeited on them too.
- The score of a player is the sum of its scores over the games played on the deals left in the pool, against the players left in the competition.

For example, take a pool of 10 deals. *R2/D2* forfeits a game on deal 3, so deal 3 is removed. *HAL-9000* forfeits on deals 5 and 7, so *HAL-9000* is removed, and deals 5 and 7 are valid again. The ranking sums, for each remaining player, the games on deals 1, 2, and 4 to 10 against the other remaining players.

> [!NOTE]
> Sweepstone is not a zero-sum game: what a player scores is not what the opponent loses, and the cards left on the table at the end of a game count for nobody. The ranking counts **points**, not wins.

## Scoring the Exam

The project work is worth up to 12 points:

- up to 6 points for the position of the player in the ranking, relative to the other players;
- up to 6 points for the ideas behind the player, as described in the individual report.

A player that does not beat *Greedor the Collector* (see [greedor.md](greedor.md)) over 10 games, one round on each of the first 5 deals of the pool, is **excluded**, as if it had never been submitted. As in the competition, a player that forfeits twice, on two of these deals, is excluded too, whatever its score, even though it plays all its games. *Greedor the Collector* itself is not ranked.

`uv run sweepstone-cup.py qualify` plays each submission in `submissions/` against *Greedor the Collector*, as in the qualification, and lists those that qualify, once the configuration and the deals are ready (see [submission.md](submission.md#3-check-the-player)).

## Running the Competition

> [!NOTE]
> See [package.md](package.md#running-the-competition) for how to run the competition: what each step does, and where the results go; [sweepstone-cup.md](sweepstone-cup.md) lists all the options of each step.

In short: edit `sweepstone.json`, in `project-work` (`init` writes it with the defaults, if it is missing; every other step needs it), with the directories, the player to beat, and the options of the games (the rounds, the time and memory limits, and so on); then run `prepare-deal` once for each deal, giving on the command line the number of cards and of discarded cards (each run with the same numbers adds a different deal of that size). Each deal keeps only the deal itself, in `deals/D/deal.json`, with its own rounds and debug mode if `prepare-deal` was given them: `qualify` and `play` take all the other options from `sweepstone.json` when they run. Then `qualify` plays the qualification against *Greedor the Collector* on the first 5 deals, `play` plays all the matches, and `rank` prints the ranking:

```sh
uv run sweepstone-cup.py init   # creates sweepstone.json
$EDITOR sweepstone.json
uv run sweepstone-cup.py prepare-deal --num-cards C1 --discarded D1
uv run sweepstone-cup.py prepare-deal --num-cards C2 --discarded D2
# ...
uv run sweepstone-cup.py prepare-deal --num-cards Cn --discarded Dn
uv run sweepstone-cup.py qualify
uv run sweepstone-cup.py play
uv run sweepstone-cup.py rank
```

> [!NOTE]
> The steps can be run again at any time. Every match is played only once, and saved in the directory of its deal, those of the qualification too. A new `qualify` plays only the submissions that are new, or whose code changed, and writes a new `deals/submissions.json`, keeping the previous one renamed with the date and time; a new `play` then plays only the matches not played yet, that is, those of the new competitors, and the matches on any deal added in the meantime. A match that lacks some rounds, such as a qualifying one, gets only those. To play some matches again anyway, those of a deal, of a player, or of both, `play` takes `--force`, alone for all of them, or with `--deal` and `--player` (see [sweepstone-cup.md](sweepstone-cup.md#play)).

> [!IMPORTANT]
> The results of the matches are stored in `deals/D/results.json`, by the signature of the code of the players, not by their `NAME`s, which are those of `deals/submissions.json`. A player renamed keeps its games; when the code of a player changes, even keeping its `NAME`, the games of its old version don't count: its matches are played from the first round by the next `qualify` and `play`. If the code of a competitor changed after `qualify`, `play` stops until `qualify` is run again.
