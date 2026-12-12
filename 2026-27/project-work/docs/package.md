# Sweepstone: the Package

## The `Player` Class

A submission is a directory `submissions/<github-handle>/` with a file `player.py` that defines a class named `Player`, derived from `sweepstone.Player`. Only `player.py` is loaded: the other files of the directory, Python modules and packages included, are for the player's own use (`player.py` can import them). The framework does not load them, but it signs them with the rest of the code, to tell whether the submissions with the same `NAME` are the same player (see [Running the Competition](#running-the-competition)). Any code the player uses beyond the course environment must be there, as source files; its authors are responsible for it, and the instructors may ask questions about it (see [submission.md](submission.md#what-the-player-may-import)).

The submission is collected from GitHub: each student's repository `sweepstone`, `https://github.com/<github-handle>/sweepstone`, is the submodule `submissions/<github-handle>/` of the course repository, pulled at the deadline. For example, for the GitHub handle `G-0x733`, `https://github.com/G-0x733/sweepstone` holds everything that goes in `submissions/G-0x733/`: `player.py`, at its top level, and any other file it uses. See [submission.md](submission.md) for what to do, step by step.

The base class, in short:

```python
type Move = int  # the card played


class Player(ABC):
    NAME: str = "Unknown Soldier"
    AUTHOR: str = ""
    POLITO_ID: str = ""

    def __init__(self) -> None: ...  # must be called by the subclass

    @abstractmethod
    def game_start(self, status: Status) -> None: ...

    @abstractmethod
    def play(self, status: Status) -> Move: ...
```

Class attributes:

- `NAME`: the name of the player. It identifies the player in the competition, and names the files of its results, so it must be a valid file name: up to 64 letters, digits, spaces, and `. _ + - ( )`, starting with a letter or a digit, and not ending with a space or a dot; `sweepstone.Player.__init__` rejects any other. Submissions with the same `NAME`, those of a team, are one player.
- `AUTHOR`: the student's full name; it must not be empty.
- `POLITO_ID`: the student's ID number at Politecnico di Torino, an `s` or a `d` followed by digits, such as `s123456`; a player without a valid one is rejected.

Methods:

- `__init__(self)`: called when the submission is loaded, at the start of each match against an opponent; the same object then plays all the games of the match. It must call `super().__init__()`, or the submission is rejected.
- `game_start(self, status)`: called at the start of each game, before the first move. Use it to reset any per-game state.
- `play(self, status) -> int`: called on each of the player's turns; it must return one of the cards in `status.hand`, within the time limit.

`game_start` and `play` are abstract and must both be defined, even if `game_start` does nothing. They both receive a `sweepstone.Status`, a copy of the game seen from the player's side; changing it has no effect on the game.

A match is the $2R$ games of a deal against one opponent, $R$ being the rounds. In each match, each player runs in its own process, so whatever a method stores in `self` is still there in later turns and in the later games of the match; the next match starts a new process with a new `Player` object. Nothing is kept from one deal to the next. The time of each call is measured inside the player's process: a call that raises an exception, or takes longer than its time limit, loses the game but keeps the state. If the process does not answer at all, or crashes, it is killed and the game is lost (see the forfeits in [tournament.md](tournament.md)); the next game of the match, if any, is played by a new process with a new `Player` object, and all the state stored so far is lost.

## The `Status` Class

`sweepstone.Status`, in short:

```python
@dataclass
class Status:
    table: set[int]
    hand: set[int]
    history: list[int]
    captured: set[int]
    deck: dict[int, int]
    # Debug only: all `None` in the competition
    discarded: set[int] | None
    opponent_hand: set[int] | None
    opponent_captured: set[int] | None
```

| Field | Content |
| --- | --- |
| `table` | The cards on the table. |
| `hand` | The cards in the player's hand. |
| `history` | All the cards played so far, by both players, in order. |
| `captured` | The cards the player has captured. |
| `deck` | The value of each card in the deck, from $1$ to $C$. |
| `discarded` | The discarded cards; `None` in the competition, filled only when `debug` is set in the options (see [Running the Competition](#running-the-competition)). |
| `opponent_hand` | The cards in the opponent's hand; `None` in the competition, filled only when `debug` is set in the options (see [Running the Competition](#running-the-competition)). |
| `opponent_captured` | The cards the opponent has captured; `None` in the competition, filled only when `debug` is set in the options (see [Running the Competition](#running-the-competition)). |

## What a Submission May Use

A submission may use only these names of the `sweepstone` package:

| Name | Content |
| --- | --- |
| `sweepstone.Player` | The base class of the players (see above). |
| `sweepstone.Status` | The game seen from the player's side (see above). |
| `sweepstone.Move` | The type of a move, the card played: an `int`. |
| `sweepstone.determine_capture(table, card)` | The cards that `card` would capture if played on `table`, itself included, following the [rules](rules.md); an empty set if it captures nothing. |

The value of each card is in `status.deck`. Everything else in the package is the framework that runs the competition, in modules whose names start with `_` (such as `sweepstone._game_manager`): a submission must not import or use it.

## Running the Competition

From the `project-work` directory, `uv run sweepstone-cup.py` runs the competition in four steps. Each step reads the configuration, [`sweepstone.json`](#sweepstonejson-the-configuration) in the current directory, or the file given with `-c`, with the directories of the competition, the player to beat, and the options of the games, and refuses to run without it. `sweepstone-cup.py init` writes it, with all the defaults and a random seed, drawn anew at each `init` but then fixed in the file, ready to edit; it stops with an error if the file already exists:

1. `sweepstone-cup.py prepare-deal` adds a deal to the pool: it creates a directory in `deals/` (creating `deals/` itself if needed) with a `deal.json` that holds the deal. The size of the deal has no default: give the number of cards and of discarded cards, with `--num-cards` and `--discarded`. The deals are numbered `000`, `001`, …, after those already in `deals/`, which are left as they are. The pool is made by running `prepare-deal` once for each deal: with the same size, each run adds a different deal of that size.
2. `sweepstone-cup.py qualify` plays each submission against the player to beat, *Greedor the Collector* by default, on the first 5 deals, prints who can run and who can't, and writes `deals/submissions.json` (see [below](#dealssubmissionsjson-the-players)). A submission is the directory `submissions/<github-handle>`; a directory whose name starts with `_` is not one, and is ignored. Its player is known by its `NAME`: the submissions with the same `NAME` and the same code (see [below](#dealssubmissionsjson-the-players)) are one player, the player of a team. If the code of the submissions with the same `NAME` differs, each group with the same code becomes a player of its own, named after the tag of its code, such as `Chaos Monkey (conflict_0x5B7E1468)` (see [submission.md](submission.md#teams)). The player to beat is the only submission whose player has the `NAME` given as `qualifier` in the configuration: if no submission has it, or more than one, `qualify` stops. A submission that can't be loaded is rejected. As in the competition, a player that forfeits on two of the deals is out, and can't run, whatever its score; it plays all its games anyway. `qualify` needs the deals: if there are none, it stops, and `prepare-deal` must run first. The qualifying matches, one round each, are saved in the directories of their deals, as those of `play` (see [below](#dealsdresultsjson-the-results-of-the-matches)): another run of `qualify` plays only the submissions that are new, or whose code changed. The previous `submissions.json` is kept, renamed with the date and time, as `deals/submissions-YYYYMMDD-HHMMSS.json`.
3. `sweepstone-cup.py play` plays, on each deal, all the matches between the competitors. The results of the matches on a deal go in its directory, in `results.json`, each match with all its games, two for each round, each player moving first once, and known only by the signatures of the code of its players, not their `NAME`s (see [below](#dealsdresultsjson-the-results-of-the-matches)). A match already played by the same code, by `qualify` too, is not played again, whatever the `NAME`s: only the rounds it lacks, if any, are played, and added to it. `--deal` and `--player` restrict `play` to the matches of some deals, or of one or two players, and `--force` plays them, or, alone, all the matches, again from the first round (see [sweepstone-cup.md](sweepstone-cup.md#play)). If the code of a competitor changed after `qualify`, `play` stops: run `qualify` again.
4. `sweepstone-cup.py rank` reads the results of the competitors and prints the ranking, following the rules of [tournament.md](tournament.md#scoring-the-project-work). Its title has the day of the most recent result it uses, from the time `play` wrote in it.

`qualify` must run before `play`, and `play` before `rank`; `prepare-deal` can run any time before `play`, as many times as needed. In `qualify` and `play`, the matches run in parallel, each on its own CPUs. `play` skips the matches whose results already exist: after an interruption, run it again to go on. After `qualify`, `sweepstone-cup.py info` lists the players, by `NAME`, with their submissions, and who can run, and `info --player PLAYER` shows a player with all its games, and why it forfeited; `qualify --force-qualify` and `--force-disqualify` let a player run, or keep it out, whatever its score. All the files are JSON: see [The JSON Files](#the-json-files) for what each holds. What the players write is shown only with `-vv` (see [below](#what-the-players-write)).

For example, a pool of 5 deals for each size, with the other options, such as the rounds and the seed, from the configuration; `qualify` uses the first 5 deals, those of 100 cards:

```sh
uv run sweepstone-cup.py init
$EDITOR sweepstone.json
for i in 1 2 3 4 5; do uv run sweepstone-cup.py prepare-deal --num-cards 100 --discarded 10; done
for i in 1 2 3 4 5; do uv run sweepstone-cup.py prepare-deal --num-cards 50 --discarded 24; done
# ...
for i in 1 2 3 4 5; do uv run sweepstone-cup.py prepare-deal --num-cards 10 --discarded 0; done
uv run sweepstone-cup.py qualify
uv run sweepstone-cup.py play
uv run sweepstone-cup.py rank
```

`uv run pytest` runs the tests of the framework, in `tests/`; more tests will be added.

### The Options of `sweepstone-cup.py`

[sweepstone-cup.md](sweepstone-cup.md) lists the commands and all their options.

### What the Players Write

`qualify` and `play` run each player in a process of its own. What the process writes on the standard output and error, such as `print`, `ic`, `logging`, and warnings, even from compiled code, is shown on the screen only with `-vv` or `--debug`, as in `uv run sweepstone-cup.py play -vv`. It is shown in the log, in italics: the lines written together, until the player is quiet for 0.1 s, are one entry, under the `NAME` of the player, such as:

```text
14:12:14 DEBUG    Greedor the Collector's output:
                  ic| player.py:21 in game_start() at 14:12:14.683
```

While `qualify` loads a submission, the entry is under the name of its directory. Without `-vv`, or `default_verbosity` set to `DEBUG`, it is dropped, and it is never saved.

## The JSON Files

All the files of the competition are JSON: `init` and `prepare-deal` write some to be edited by hand, the other steps write the others for the steps after them. In each, a list of numbers is on one line.

| File | Written by | Read by | Content |
| --- | --- | --- | --- |
| `sweepstone.json`, or the file given with `-c` | `init`, or by hand | every step but `init` | The configuration: the directories, the player to beat, and the options of the games. |
| `deals/D/deal.json` | `prepare-deal` | `qualify`, `play` | A deal of the pool, with its rounds and debug mode, if given. |
| `deals/submissions.json` | `qualify`, `info` | `info`, `play`, `rank` | The players, the competitors, and the qualification. |
| `deals/submissions-YYYYMMDD-HHMMSS.json` | `qualify` | nobody | A previous `submissions.json`, kept as a backup. |
| `deals/D/results.json` | `qualify`, `play` | `qualify`, `play`, `rank` | The results of the matches on deal D, by the signatures of the players. |

### `sweepstone.json`: the Configuration

The configuration is `sweepstone.json`, in the current directory, or the file given with `-c`. It holds the directories of the competition, the player to beat, and the options of the games: every step but `init` reads it, and refuses to run without it. `qualify` and `play` play every deal with the options of the configuration as it is when they run, but for the rounds and the debug mode of a deal, if its [`deal.json`](#dealsddealjson-a-deal-of-the-pool) sets them; the limits given on their command line override those of the configuration for that run.

`sweepstone-cup.py init` writes the configuration with all the keys, ready to edit: the defaults, but for `seed`, which is 42, so that the same runs of `prepare-deal` make the same pool, and the options given to `init` (see [sweepstone-cup.md](sweepstone-cup.md#init)). If the file already exists, `init` stops with an error and leaves it as it is:

```json
{
    "directories": {
        "deals": "deals",
        "submissions": "submissions"
    },
    "qualifier": "Greedor the Collector",
    "default_verbosity": "WARNING",
    "seed": 2718281828,
    "default_rounds": 1,
    "limits": {
        "time": {
            "load": 30.0,
            "game_start": 10.0,
            "play": 2.0
        },
        "memory": 8.0,
        "cpu": 1
    },
    "debug": false
}
```

All the keys are optional; a key left out takes its default, so an empty object, `{}`, gives all the defaults:

- `directories`: the paths of the directories, relative to the current directory: the pool of `deals`, with the results of the matches (default: `deals`), and the `submissions`, one directory each (default: `submissions`).
- `qualifier`: the `NAME` of the player to beat, which must be the player of one of the submissions, and of one only (default: `Greedor the Collector`, the player of `submissions/avid-accumulator`).
- `default_verbosity`: the level of the messages on the screen when `sweepstone-cup.py` runs without `-q`, `-v`, or `-vv`: `WARNING`, only the warnings and the errors; `INFO`, as `-v`, also the progress; `DEBUG`, as `-vv` or `--debug`, also every game, and what the players write. The case is ignored (default: `WARNING`).
- `seed`: the seed of the random deals; each deal is drawn from the seed and its number, so that the same runs of `prepare-deal` make the same pool. Without it, a warning says that the pool changes at each run.
- `default_rounds`: the rounds each pair of players plays on a deal, unless the deal sets its own; in each round, each player moves first once (default: 1). The qualification always plays one round.
- `limits`: the limits of each player:
  - `time`: the time limits, in seconds, of loading the player, `__init__` included (`load`), of `game_start`, and of each move (`play`) (default: as in the example).
  - `memory`: the memory of each player, in GiB, or `null` for no limit (default: 8.0).
  - `cpu`: the number of CPUs of each player, or `null` for no limit (default: 1).
- `debug`: with `true`, the players see the hidden cards in `discarded`, `opponent_hand`, and `opponent_captured` of their `Status`, unless the deal sets its own debug mode (default: `false`).

The size of the deals is not in the configuration, as each deal has its own: it is given to `prepare-deal`, with `--num-cards` and `--discarded`. The memory and CPU limits are enforced only on Linux.

### `deals/D/deal.json`: a Deal of the Pool

Each run of `prepare-deal` writes one, for the deal it adds, in `deals/000/deal.json`, `deals/001/deal.json`, and so on. It holds the `deal`: the hand of the player that moves first (`player1`), the hand of the other player (`player2`), and the cards that are not dealt (`unused`), each card from $1$ to $C$ exactly once. It also holds the `rounds` and the `debug` mode of the deal, but only if `prepare-deal` was given `--rounds` or `--debug-mode`; otherwise, those of the configuration apply. It can be edited by hand, before `play`, for example to add `rounds` to that deal only. For example, with 8 cards, 2 of them discarded, and 3 rounds:

```json
{
    "deal": {
        "player1": [1, 2, 6],
        "player2": [4, 5, 8],
        "unused": [3, 7]
    },
    "rounds": 3
}
```

### `deals/submissions.json`: the Players

The `deals/submissions.json` written by `qualify` is all that `info`, `play`, and `rank` need. It holds the `NAME` of the player to beat (`qualifier`), the directory of the submissions, the qualifying deals, each player that can be loaded with its submissions (`players`), the id of each player, a number, 1, 2, … in the order of the `NAME`s, shown first in every table of players and taken by `--player` (`ids`), the signature of the code of each submission (`signatures`), the `NAME`s of the `competitors`, why each other player can't run (`excluded`), why each submission that is not a player isn't (`rejected`), and, for each player that played the `qualification`, its total score over the 10 games against *Greedor the Collector*, one round on each of the 5 deals, followed by Greedor's total in the same games. Greedor has no totals: a player never plays against itself, not even with `--no-qualifier`. For example, with two students who chose the same `NAME` for different players:

```json
{
    "qualifier": "Greedor the Collector",
    "submissions": "submissions",
    "deals": ["000", "001", "002", "003", "004"],
    "players": {
        "Chaos Monkey": ["anarchic-ape", "ascending-anvil"],
        "Greedor the Collector": ["avid-accumulator"],
        "Sequential Hammer (conflict_0x5B7E1468)": ["joe-bloggs"],
        "Sequential Hammer (conflict_0x7D93A5F6)": ["ann-other"]
    },
    "ids": {
        "Chaos Monkey": 1,
        "Greedor the Collector": 2,
        "Sequential Hammer (conflict_0x5B7E1468)": 3,
        "Sequential Hammer (conflict_0x7D93A5F6)": 4
    },
    "signatures": {
        "anarchic-ape": "9c1e…(128 hexadecimal digits)",
        "ann-other": "5b0f…",
        "ascending-anvil": "9c1e…",
        "avid-accumulator": "e5a0…",
        "joe-bloggs": "07d4…",
        "mallory": "c2a7…"
    },
    "competitors": ["Chaos Monkey", "Sequential Hammer (conflict_0x7D93A5F6)"],
    "excluded": {
        "Sequential Hammer (conflict_0x5B7E1468)": "does not beat Greedor the Collector (1482 - 15852)"
    },
    "rejected": {"mallory": "can't be loaded: ValueError: Class Player is not initialized: call `super().__init__()` in its `__init__`"},
    "qualification": {
        "Chaos Monkey": [17321, 14004],
        "Sequential Hammer (conflict_0x5B7E1468)": [1482, 15852],
        "Sequential Hammer (conflict_0x7D93A5F6)": [16050, 14211]
    }
}
```

The signature of a submission is the 512-bit BLAKE2b of the files of its code: its Python files (`.py`), and those that look like data, such as `.json`, `.yaml`, `.csv`, `.sql`, `.dat`, `.bin`, `.npy`, `.pkl`, or `.pt` (the whole list is `SIGNED_SUFFIXES`, in `sweepstone/_signature.py`); the others, such as `README.md`, notes in `.txt`, or pictures, don't count. The tag in the `NAME` of a player in conflict is the 32-bit BLAKE2b of the signature. The signature ignores what may differ between the submissions of a team: `AUTHOR` and `POLITO_ID` in `player.py`, and what editors may change on their own, such as blanks, tabs, indentation, line ends, and, in Python files, quotes and comments. Hidden files, such as `.gitignore` and the `.git` of a submodule, and `__pycache__` are left out. `play` checks the signatures, and stops if the code of a competitor changed after `qualify`.

Each run of `qualify` writes a new `submissions.json`, and keeps the previous one renamed with the date and time, as `deals/submissions-YYYYMMDD-HHMMSS.json`; nothing reads the backups.

### `deals/D/results.json`: the Results of the Matches

`qualify` and `play` write one for each deal, in its directory, with all the matches played on it. A player is known in it only by the signature of its code, as in [`submissions.json`](#dealssubmissionsjson-the-players), never by its `NAME`: the `NAME`s shown on the screen and in the ranking are those of `submissions.json`. So, a player renamed, such as `Chaos Monkey (conflict_0x5B7E1468)` after a conflict, keeps the games it played under its old `NAME`; a player whose code changed, even with the same `NAME`, has played no game yet. The file holds `matches`, a list; for each match:

- `signatures`: the signatures of the code of the two players, in alphabetical order: the first is side 0, the second side 1.
- `played`: when the match ended, or its last rounds, in local time with its offset from UTC, such as `"2026-12-09T15:30:00+01:00"`.
- `games`: the games of the match, two for each round, side 0 moving first and side 1 moving first. For each game, the `round` (from 0), the side that moved `first`, the `scores` of the two sides, the sides that `forfeited` (an empty list if none did), the `reasons` why each side forfeited (`null` for a side that didn't), such as `"play(): IndexError: list index out of range"`, and the `history`, all the cards played, by both players, in order, as in [`Status`](#the-status-class).
- `move_times`: for each side, the time of its moves over the whole match, in seconds: their number (`count`), their sum (`total`), and the longest (`max`).

For example, one match of one round on the deal above, between *Greedor the Collector*, side 0, and *Chaos Monkey*, side 1 (the signatures, 128 hexadecimal digits each, are cut short):

```json
{
    "matches": [
        {
            "signatures": ["51ab…", "9c3f…"],
            "played": "2026-12-09T15:30:00+01:00",
            "games": [
                {
                    "round": 0,
                    "first": 0,
                    "scores": [2, 0],
                    "forfeited": [],
                    "reasons": [null, null],
                    "history": [1, 5, 6, 8, 2, 4]
                },
                {
                    "round": 0,
                    "first": 1,
                    "scores": [22, 0],
                    "forfeited": [],
                    "reasons": [null, null],
                    "history": [1, 4, 2, 5, 6, 8]
                }
            ],
            "move_times": [
                {"count": 6, "total": 8.92e-05, "max": 2.72e-05},
                {"count": 6, "total": 3.08e-05, "max": 1.07e-05}
            ]
        }
    ]
}
```

The file is written again at the end of each match, so it holds whole rounds. A match is played only once: when it is in the file, `qualify` and `play` play only the rounds it lacks, if any, and add them to it; with more rounds than a deal asks for, only its first rounds count. To play some matches again anyway, give `play` the `--force` option, with the deals or the players they are of (see [sweepstone-cup.md](sweepstone-cup.md#play)); to play all the matches of a deal again, `--force --deal D`, and all the matches of the competition, `--force` alone.
