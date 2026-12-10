# Sweepstone: the Command Line

`sweepstone-cup.py` runs the Sweepstone competition. Run it from the `project-work` directory:

```sh
uv run sweepstone-cup.py COMMAND [OPTIONS] [-q | -v | -vv] [-c FILE]
```

Every command but `init` reads the configuration, `sweepstone.json` or the file given with `-c`, and refuses to run without it: it holds the directories, the player to beat, and the options of the games (see [package.md](package.md#sweepstonejson-the-configuration)). `sweepstone-cup.py --help`, `-h`, or `help`, lists the commands and the options they all take, and `sweepstone-cup.py COMMAND --help`, `-h`, or `sweepstone-cup.py help COMMAND`, the options of a command.

## The Commands

- `init` writes the configuration, with the defaults, a random seed, and the options given.
- `prepare-deal` adds one deal, of the size given, to the pool; run it once for each deal.
- `qualify` plays each submission against the player to beat on the first 5 deals, and lists who qualified for the competition, as `info` does, with the scores of the qualification, but without the player to beat.
- `info` lists the players, by `NAME`, with their ids, their submissions, and who qualified for the competition, or, with `--player`, shows a player with all its games.
- `play` plays, on each deal, all the matches between the competitors, or only those of some deals or players.
- `rank` prints the ranking.
- `help` shows the help, as `--help`, or, with the name of a command, that of the command.

Every match is saved in the `results.json` of its deal, the qualifying ones too, and played only once: when run again, `qualify` and `play` skip the matches already played, and play only the rounds a match lacks, if any. A match is known only by the signatures of the code of its players: a player renamed keeps its games, and a player whose code changed plays its matches from the first round. The `NAME`s shown are those of `deals/submissions.json`.

What the players write, such as `print` and `ic`, is shown only with `-vv`, in the log, under the `NAME` of the player (see [package.md](package.md#what-the-players-write)).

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
| `-h`, `--help` | Shows help for the specific command, and exits. |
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
| `--max-time-load SECONDS` | `load` in `time` in `limits` | Limits the time to load a player, `__init__` included (default: 30.0). |
| `--max-time-game-start SECONDS` | `game_start` in `time` in `limits` | Limits the time of `game_start` of each player (default: 10.0). |
| `--max-time-play SECONDS` | `play` in `time` in `limits` | Limits the time of each move of a player (default: 2.0). |
| `--max-memory GIB` | `memory` in `limits` | Limits the memory of each player (default: 8.0). |
| `--max-cpu N` | `cpu` in `limits` | Limits the CPUs of each player (default: 1). |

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

Plays each submission against the player to beat, one round on each of the first 5 deals. As in the competition, a player that forfeits on two deals can't run, whatever its score; it plays all its games anyway. `--force-qualify` and `--force-disqualify` decide by hand, whatever the scores, until `qualify` runs again; the players they name are checked before any game is played. A directory of the submissions whose name starts with `_`, such as `submissions/_draft`, is not a submission: it is ignored, and `-v` says so. The limits given override those of the configuration for this run.

| Option | Content |
| --- | --- |
| `--no-qualifier` | Lets all the submissions that can be loaded run, whatever their score, the player to beat included, which has no score: a player never plays against itself. |
| `--force-qualify PLAYER` | Lets `PLAYER`, by id, `NAME`, or submission, as `info` lists them, run in the competition, whatever its score; give it once for each player. |
| `--force-disqualify PLAYER` | Keeps `PLAYER`, by id, `NAME`, or submission, out of the competition, whatever its score; give it once for each player. |
| `--max-time-load SECONDS` | Limits the time to load a player, `__init__` included. |
| `--max-time-game-start SECONDS` | Limits the time of `game_start` of each player. |
| `--max-time-play SECONDS` | Limits the time of each move of a player. |
| `--max-memory GIB` | Limits the memory of each player. |
| `--max-cpu N` | Limits the CPUs of each player. |
| `--jobs N` | The matches run in parallel (default: as many as the CPUs allow). |

### `info`

Lists the players of `deals/submissions.json`, written by `qualify`: the id of each, a number, then its `NAME`, its submissions, and whether it is qualified to run in the competition: a green ✔ or a red ✘. The player to beat is marked with a yellow `*`, explained under the table. The submissions that can't be loaded come last, with a ✘ and no id, under the `NAME` written in their code, if it can be read, or *Unknown soldier*. `play --player` takes a player by its id, its `NAME`, or one of its submissions. The ids are 1, 2, … in the order of the `NAME`s, written by `qualify` in `deals/submissions.json`, so they change only when `qualify` finds other players; the submissions that can't be loaded have none. Every table of players, those of `qualify` and `rank` too, starts with the id, the player, and its submission.

| Option | Content |
| --- | --- |
| `--player PLAYER` | Shows `PLAYER`, by id, `NAME`, or submission, instead of the list: its id, `NAME`, submissions, whether it qualified, its score in the qualification, and why it can't run, if so; then each game saved for it, on every deal and against every other player, the qualifying ones included, with the round, who moved first, the two scores, `na` for a side that forfeited, and, in the notes, why, as *Forfeited: …* or *Opponent forfeited: …*; last, a table with its games, points, deals forfeited, and the mean and longest time of its moves, over all those games. For a submission that can't be loaded, why. |

### `play`

Plays all the matches between the competitors, on all the deals, or only those chosen with `--deal` and `--player`. As always, a match already played is not played again, and only the rounds it lacks are; with `--force`, the matches chosen, or, without `--deal` and `--player`, all of them, are played again from the first round, and replace those saved. For example, `play --force --deal 7 --player "Chaos Monkey"` plays again the matches of *Chaos Monkey* against all the other competitors on deal 007, and `play --force --player "Chaos Monkey" --player 3`, if 3 is the id of *Greedor the Collector*, plays again their match on every deal. The limits given override those of the configuration for this run.

| Option | Content |
| --- | --- |
| `--deal D` | Restricts the matches to those on deal `D`, such as `007` or `7`; give it once for each deal, or give several at once, such as `1,3,5` (default: all the deals). |
| `--player PLAYER` | Restricts the matches to those of the competitor `PLAYER`, by id, `NAME`, or submission, as `info` lists them (a `NAME` wins over an id, and an id over a submission), against all the others; given twice, only the match between the two (default: all the competitors). |
| `--force` | Plays the matches even if already played, from the first round: those chosen with `--deal` and `--player`, or all of them. |
| `--max-time-load SECONDS` | Limits the time to load a player, `__init__` included. |
| `--max-time-game-start SECONDS` | Limits the time of `game_start` of each player. |
| `--max-time-play SECONDS` | Limits the time of each move of a player. |
| `--max-memory GIB` | Limits the memory of each player. |
| `--max-cpu N` | Limits the CPUs of each player. |
| `--jobs N` | The matches run in parallel (default: as many as the CPUs allow). |

### `rank`

Prints the ranking, titled with the day of the most recent result it uses, such as *Sweepstone Competition on Wednesday, December 9 2026*: the id, the `NAME`, and the points of each player, by points. The other figures of a player, such as its games, its forfeits, and the times of its moves, are shown by `info --player`.

| Option | Content |
| --- | --- |
| `--bar` | Adds a bar to each player, in its color, as long as its points, the longest filling the terminal. |
| `--deal D` | Restricts the ranking to the games on deal `D`, as `play` takes it, as if the pool were only those deals, its forfeits included; a note under the table lists them (default: all the deals). |
| `--player PLAYER` | Shows, instead of the ranking, the games and the points of the competitor `PLAYER`, by id, `NAME`, or submission, as `info` lists them, on each deal, with those of all its opponents against it, and their totals; given twice, only the games of the first against the second, with the points of each, those of the second under its `NAME`. By the same rules as the ranking: a deal removed from the pool, and the games against a player removed, score nothing, as the notes under the table say; with `--bar`, a bar for each deal. |
