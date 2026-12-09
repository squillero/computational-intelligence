# Sweepstone: the Command Line

`sweepstone-cup.py` runs the Sweepstone competition. Run it from the `project-work` directory:

```sh
uv run sweepstone-cup.py COMMAND [OPTIONS] [-q | -v | -vv] [-c FILE]
```

Every command but `init` reads the configuration, `sweepstone.json` or the file given with `-c`, and refuses to run without it: it holds the directories, the player to beat, and the options of the games (see [package.md](package.md#sweepstonejson-the-configuration)). `sweepstone-cup.py --help`, `-h`, or `help`, lists the commands and the options they all take, and `sweepstone-cup.py COMMAND --help`, `-h`, or `sweepstone-cup.py help COMMAND`, the options of a command.

## The Commands

- `init` writes the configuration, with the defaults, a random seed, and the options given.
- `prepare-deal` adds one deal, of the size given, to the pool; run it once for each deal.
- `qualify` plays each submission against the player to beat on the first 5 deals, and lists who can run in the competition.
- `play` plays, on each deal, all the matches between the competitors; it skips those already played.
- `rank` prints the ranking.
- `help` shows the help, as `--help`, or, with the name of a command, that of the command.

What the players write, such as `print` and `ic`, is shown only with `-vv`, each line after the `NAME` of the player in brackets (see [package.md](package.md#what-the-players-write)).

For example, a pool of 10 deals, of 10, 20, …, 100 cards, with 0, 4, …, 36 of them discarded, and the other options from the configuration; `qualify` uses the first 5:

```sh
uv run sweepstone-cup.py init
# $EDITOR sweepstone.json
for i in {1..10}; do
    uv run sweepstone-cup.py prepare-deal --num-cards $((i * 10)) --discarded $(((i - 1) * 4))
done
uv run sweepstone-cup.py qualify
uv run sweepstone-cup.py play
uv run sweepstone-cup.py rank
```

## The Options

`-h`, `-v`, `-q`, and `-c` are the only options with a short name. An option that takes a number of GiB or CPUs, or a seed, also takes `none`, for no limit or no seed.

### All the Commands

After the command, as in `uv run sweepstone-cup.py qualify -v`.

| Option | Content |
| --- | --- |
| `-q`, `--quiet` | Shows only the warnings and the errors (`WARNING`). |
| `-v`, `--verbose` | Also shows the progress (`INFO`). |
| `-vv`, `--debug` | Also shows every game, and what the players write (`DEBUG`). |
| `-c FILE`, `--configuration FILE` | The configuration (default: `sweepstone.json`). |

Without `-q`, `-v`, or `-vv`, the level of the messages is `default_verbosity` of the configuration, `WARNING` by default: only the warnings and the errors. `-q` excludes the others.

### `init`

Writes the configuration, if it does not exist yet; each option sets a key of it.

| Option | Key | Content |
| --- | --- | --- |
| `--deals DIR` | `deals` in `directories` | The directory of the deals (default: `deals`). |
| `--submissions DIR` | `submissions` in `directories` | The directory of the submissions (default: `submissions`). |
| `--qualifier NAME` | `qualifier` | The `NAME` of the player to beat, one of the submissions (default: `Greedor the Collector`). |
| `--default-verbosity LEVEL` | `default_verbosity` | The level of the messages without `-q`, `-v`, or `-vv`: `WARNING`, `INFO` (as `-v`), or `DEBUG` (as `-vv`, with what the players write), in any case (default: `WARNING`). |
| `--seed N` | `seed` | The seed of the random deals (default: a random number, drawn at each `init` and then kept in the configuration). |
| `--default-rounds R` | `default_rounds` | The rounds of the deals prepared without `--rounds` (default: 1). |
| `--debug-mode`, `--no-debug-mode` | `debug` | Whether the players see the hidden cards (default: `--no-debug-mode`). |
| `--max-time-load SECONDS` | `load` in `time` in `limits` | The time to load a player, `__init__` included (default: 30.0). |
| `--max-time-game-start SECONDS` | `game_start` in `time` in `limits` | The time of `game_start` (default: 10.0). |
| `--max-time-play SECONDS` | `play` in `time` in `limits` | The time of each move (default: 2.0). |
| `--max-memory GIB` | `memory` in `limits` | The memory of each player (default: 8.0). |
| `--max-cpu N` | `cpu` in `limits` | The CPUs of each player (default: 1). |

### `prepare-deal`

Adds a deal to the pool, in `deals/D/deal.json`. `--rounds` and `--debug-mode`, if given, are written in the deal, and override the configuration for that deal only.

| Option | Content |
| --- | --- |
| `--num-cards N` | **Required:** $C$, the number of cards in the deck. |
| `--discarded N` | **Required:** the number of cards that are not dealt; the others must be an even number, at least 2. |
| `--rounds R` | The rounds each pair of players plays on the deal; in each round, each player moves first once (default: `default_rounds` of the configuration). |
| `--debug-mode`, `--no-debug-mode` | Whether the players see the hidden cards on the deal (default: `debug` of the configuration). |
| `--seed N` | The seed of the deal (default: `seed` of the configuration). |

### `qualify`

Plays each submission against the player to beat, one round on each of the first 5 deals. The limits given override those of the configuration for this run.

| Option | Content |
| --- | --- |
| `--all` | Lets all the submissions that can be loaded run, whatever their score, the player to beat included, which also plays the qualification against itself. |
| `--max-time-load SECONDS` | The time to load a player, `__init__` included. |
| `--max-time-game-start SECONDS` | The time of `game_start`. |
| `--max-time-play SECONDS` | The time of each move. |
| `--max-memory GIB` | The memory of each player. |
| `--max-cpu N` | The CPUs of each player. |
| `--jobs N` | The matches run in parallel (default: as many as the CPUs allow). |

### `play`

Plays all the matches between the competitors, on all the deals. The limits given override those of the configuration for this run.

| Option | Content |
| --- | --- |
| `--max-time-load SECONDS` | The time to load a player, `__init__` included. |
| `--max-time-game-start SECONDS` | The time of `game_start`. |
| `--max-time-play SECONDS` | The time of each move. |
| `--max-memory GIB` | The memory of each player. |
| `--max-cpu N` | The CPUs of each player. |
| `--jobs N` | The matches run in parallel (default: as many as the CPUs allow). |

### `rank`

Prints the ranking, titled with the day of the most recent result it uses, such as *Sweepstone Competition on Wednesday, December 9 2026*. It has no options of its own.
