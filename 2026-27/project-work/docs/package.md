# Sweepstone: the Package

## The `Player` Class

A submission is a directory `submissions/<github-handle>/` with a file `player.py` that defines a class named `Player`, derived from `sweepstone.Player`. Only `player.py` is loaded: the other files of the directory, Python modules and packages included, are for the player's own use (`player.py` can import them). The framework does not load them, but it signs them with the rest of the code, to tell whether the submissions with the same `NAME` are the same player (see [Running the Competition](#running-the-competition)). Any code the player uses beyond the course environment must be there, as source files; its authors are responsible for it, and the instructors may ask questions about it (see [submission.md](submission.md#what-the-player-may-import)).

The submission is collected from GitHub: the content of the directory `sweepstone`, at the top level of the repository each student uses for the course, is copied into `submissions/<github-handle>/`. For example, for the GitHub handle `G-0x733` and the repository `ci26`, `https://github.com/G-0x733/ci26` holds in `sweepstone/` everything that goes in `submissions/G-0x733/`: `player.py`, and any other file it uses. See [submission.md](submission.md) for what to do, step by step.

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

    @abstractmethod
    def game_end(self, status: Status) -> None: ...
```

Class attributes:

- `NAME`: the name of the player. It identifies the player in the competition, and names the files of its results, so it must be a valid file name: up to 64 letters, digits, spaces, and `. _ + - ( )`, starting with a letter or a digit, and not ending with a space or a dot; `sweepstone.Player.__init__` rejects any other. Submissions with the same `NAME`, those of a team, are one player.
- `AUTHOR`: the student's full name; it must not be empty.
- `POLITO_ID`: the student's ID number at Politecnico di Torino, an `s` or a `d` followed by digits, such as `s123456`; a player without a valid one is rejected.

Methods:

- `__init__(self)`: called when the submission is loaded, at the start of each match against an opponent; the same object then plays all the games of the match. It must call `super().__init__()`, or the submission is rejected.
- `game_start(self, status)`: called at the start of each game, before the first move. Use it to reset any per-game state.
- `play(self, status) -> int`: called on each of the player's turns; it must return one of the cards in `status.hand`, within the time limit.
- `game_end(self, status)`: called when the game is over, with the final state, for example to learn from the outcome.

`game_start`, `play` and `game_end` are abstract and must all be defined, even if they do nothing. They all receive a `sweepstone.Status`, a copy of the game seen from the player's side; changing it has no effect on the game.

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

From the `project-work` directory, `uv run python sweepstone-cup.py` runs the competition in four steps:

1. `sweepstone-cup.py prepare-deal` adds deals to the pool: for each deal, it creates a directory in `deals/` (creating `deals/` itself if needed) with a `deal.json` that holds the deal and its options of the games. The deals are numbered `000`, `001`, …, after those already in `deals/`, which are left as they are. As all the deals of one run have the same size, the pool is made by running `prepare-deal` several times, with different options.
2. `sweepstone-cup.py qualify` plays each submission against squillero's player (i.e., *Greedor the Collector*) on the first 5 deals, prints who can run and who can't, and writes `deals/submissions.json` (see below). A submission is the directory `submissions/<github-handle>`, and its player is known by its `NAME`: the submissions with the same `NAME` and the same code (see below) are one player, the player of a team. If the code of the submissions with the same `NAME` differs, each group with the same code becomes a player of its own, named after the tag of its code, such as `Chaos Monkey (conflict_0x5B7E1468)` (see [submission.md](submission.md#teams)). A submission that can't be loaded, or whose player has the `NAME` of *Greedor the Collector*, is rejected. If there are no deals yet, `qualify` first prepares the 5 qualifying deals, as `prepare-deal` does with the options in `sweepstone.json`. Each run of `qualify` plays all the submissions again, from scratch, and keeps none of the qualifying matches: only the previous `submissions.json` is kept, renamed with the date and time, as `deals/submissions-YYYYMMDD-HHMMSS.json`.
3. `sweepstone-cup.py play` plays, on each deal, all the matches between the competitors. The results of each match go in the directory of the deal, in `A - B.json`, where `A` and `B` are the `NAME`s of the two players in alphabetical order (such as `Chaos Monkey - Sequential Hammer.json`); the file holds all the games, two for each round, A moving first and B moving first. If the code of a competitor changed after `qualify`, `play` stops: run `qualify` again.
4. `sweepstone-cup.py rank` reads the results of the competitors and prints the ranking, following the rules of [tournament.md](tournament.md#scoring-the-project-work).

The `deals/submissions.json` written by `qualify` is all that `play` and `rank` need. It holds the player to beat (`qualifier`, and its `qualifier_player`), the directory of the submissions, the qualifying deals, each player that can be loaded with its submissions (`players`), the signature of the code of each submission (`signatures`), the `NAME`s of the `competitors`, why each other player can't run (`excluded`), why each submission that is not a player isn't (`rejected`), and, for each player that played the `qualification`, its total score over the 10 games against *Greedor the Collector*, one round on each of the 5 deals, followed by Greedor's total in the same games. For example, with two students who chose the same `NAME` for different players:

```json
{
    "qualifier": "Greedor the Collector",
    "qualifier_player": "submissions/squillero/player.py",
    "submissions": "submissions",
    "deals": ["000", "001", "002", "003", "004"],
    "players": {
        "Chaos Monkey": ["jane-doe", "john-doe"],
        "Greedor the Collector": ["squillero"],
        "Sequential Hammer (conflict_0x5B7E1468)": ["joe-bloggs"],
        "Sequential Hammer (conflict_0x7D93A5F6)": ["ann-other"]
    },
    "signatures": {
        "ann-other": "5b0f…(128 hexadecimal digits)",
        "jane-doe": "9c1e…",
        "joe-bloggs": "07d4…",
        "john-doe": "9c1e…",
        "mallory": "c2a7…",
        "squillero": "e5a0…"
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

The signature of a submission is the 512-bit BLAKE2b of all its files, and the tag in the `NAME` of a player in conflict is the 32-bit BLAKE2b of the signature. The signature ignores what may differ between the submissions of a team: `AUTHOR` and `POLITO_ID` in `player.py`, and what editors may change on their own, such as blanks, tabs, indentation, line ends, and, in Python files, quotes and comments. Hidden files and `__pycache__` are left out. `play` checks the signatures, and stops if the code of a competitor changed after `qualify`.

`qualify` must run before `play`, and `play` before `rank`; `prepare-deal` can run any time before `play`, as many times as needed. In `qualify` and `play`, the matches run in parallel, each on its own CPUs. `play` skips the matches whose results already exist: after an interruption, run it again to go on. All the files are JSON.

For example, a pool of deals of several sizes, 5 for each size, three rounds each; `qualify` uses the first 5 deals, those of the first `prepare-deal`:

```sh
$EDITOR sweepstone.json
uv run python sweepstone-cup.py prepare-deal --num-deals 5 --num-cards 100 --discarded 10 --rounds 3 --seed 42
uv run python sweepstone-cup.py prepare-deal --num-deals 5 --num-cards 50 --discarded 24 --rounds 3 --seed 42
# ...
uv run python sweepstone-cup.py prepare-deal --num-deals 5 --num-cards 10 --discarded 0 --rounds 3 --seed 42
uv run python sweepstone-cup.py qualify
uv run python sweepstone-cup.py play
uv run python sweepstone-cup.py rank
```

`uv run pytest` runs the tests of the framework, in `tests/`; more tests will be added.

### The Options of `sweepstone-cup.py`

The command line is `sweepstone-cup.py [-v] [-d DIR] STEP [OPTIONS]`: the options of all the steps come before the step, the others after it. The options of the games, in `prepare-deal`, override the keys of the same name in the options file (see below). `sweepstone-cup.py --help` lists the steps, and `sweepstone-cup.py STEP --help` the options of a step.

| Option | Step | Content |
| --- | --- | --- |
| `-v`, `--verbose` | all | Logs every game. |
| `-d DIR`, `--deals DIR` | all | The directory of the deals (default: `deals`). |
| `-n N`, `--num-deals N` | `prepare-deal` | The number of deals to add to the pool (default: 5, the deals of the qualification). |
| `-o FILE`, `--options FILE` | `prepare-deal` | The JSON file with the options of the games (default: `sweepstone.json`). |
| `--num-cards N` | `prepare-deal` | Sets `num_cards`. |
| `--discarded N` | `prepare-deal` | Sets `discarded`. |
| `--deal FILE` | `prepare-deal` | Sets `deal`, read from a JSON file that holds only the deal, such as `{"player1": [1, 4, 6, 9], "player2": [2, 3, 7, 10], "unused": [5, 8]}`. |
| `--deal -` | `prepare-deal` | Drops `deal`: random deals. |
| `--seed N` | `prepare-deal` | Sets `seed`; `none` for no seed. |
| `-r R`, `--rounds R` | `prepare-deal` | Sets `rounds`. |
| `--timeout-load SECONDS` | `prepare-deal` | Sets `load` in `timeouts`. |
| `--timeout-game-start SECONDS` | `prepare-deal` | Sets `game_start` in `timeouts`. |
| `--timeout-play SECONDS` | `prepare-deal` | Sets `play` in `timeouts`. |
| `--timeout-game-end SECONDS` | `prepare-deal` | Sets `game_end` in `timeouts`. |
| `--memory-limit GIB` | `prepare-deal` | Sets `memory_limit`; `none` for no limit. |
| `--cpus N` | `prepare-deal` | Sets `cpus`; `none` for no limit. |
| `--debug`, `--no-debug` | `prepare-deal` | Sets `debug`. |
| `SUBMISSIONS` | `qualify` | The directory of the submissions (default: `submissions`). |
| `-g FILE`, `--qualifier FILE` | `qualify` | The player to beat (default: `submissions/squillero/player.py`, *Greedor the Collector*). |
| `-a`, `--all` | `qualify` | Lets all the submissions that can be loaded run, whatever their score, the player to beat included. |
| `-j N`, `--jobs N` | `qualify`, `play` | The number of matches run in parallel (default: as many as the CPUs allow). |

### The Options of the Games

The `sweepstone.json` of the `project-work` directory holds the global options of the games. `prepare-deal` reads them from `sweepstone.json`, in the current directory, or from the file given with `--options`; without either, it uses the defaults, the same as in the `sweepstone.json` of `project-work`. It applies the options given on its command line, and copies the result into the `deal.json` of each deal it makes, `deals/D/deal.json`, adding the deal itself, which takes the place of `num_cards`, `discarded`, and `seed`. Thus, a later change to the global options does not affect the deals already in the pool, and the options of a single deal can be changed by editing its `deal.json`, before `play`. An example, with a fixed deal of 10 cards, 2 of them discarded:

```json
{
    "deal": {"player1": [1, 4, 6, 9], "player2": [2, 3, 7, 10], "unused": [5, 8]},
    "timeouts": {"load": 30, "game_start": 10, "play": 2, "game_end": 10},
    "memory_limit": 8,
    "cpus": 1,
    "debug": false
}
```

All the keys are optional:

- `num_cards`: $C$, the number of cards in the deck (default: 100).
- `discarded`: the number of cards that are not dealt, $C - 2 c_p$ (default: 10). The others are dealt to the two players, so they must be an even number, at least 2.
- `deal`: a fixed deal, used for all the games: the hand of the player that moves first (`player1`), the hand of the other player (`player2`), and the cards that are not dealt (`unused`). It must hold each card from $1$ to $C$ exactly once; as it sets the size of the deck, it can't be given with `num_cards` or `discarded`. Without `deal`, the default, the deals of the pool are random.
- `seed`: the seed of the random deals; each deal is drawn from the seed and its number, so that the same runs of `prepare-deal` make the same pool. Without it, a warning says that the pool changes at each run.
- `rounds`: the rounds each pair of players plays on each deal; in each round, each player moves first once (default: 1). The qualification always plays one round.
- `timeouts`: the time limits, in seconds (default: as in the example).
- `memory_limit`: the memory of each player, in GiB, or `null` for no limit (default: 8).
- `cpus`: the number of CPUs of each player, or `null` for no limit (default: 1).
- `debug`: with `true`, the players see the hidden cards in `discarded`, `opponent_hand`, and `opponent_captured` of their `Status` (default: `false`).

The memory and CPU limits are enforced only on Linux.
