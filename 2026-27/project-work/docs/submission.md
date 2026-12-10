# Sweepstone: the Submission

What to do, step by step, to take part in the competition: set up the two repositories, write the player, check it, and push it to GitHub.

> [!IMPORTANT]
> The deadline is 168 hours (7 days) before the start of the official timeslot of the exam.

## Where the Submission Lives

Your submission is the directory `sweepstone`, at the top level of the GitHub repository you use for the course. At the deadline, the content of that directory is fetched and copied into `submissions/<github-handle>/` of the course repository, `computational-intelligence`, where `sweepstone-cup.py` runs it.

For example, Ms. Ada Lovelace, whose GitHub handle is `G-0x733`, uses the repository `ci26` for the course:

```text
https://github.com/G-0x733/ci26
├── ...                  (Ada's other course work)
└── sweepstone/          ← the submission
    ├── player.py
    ├── strategy.py      (a module that player.py imports, if any)
    └── weights.json     (a data file that player.py reads, if any)
```

At the deadline, the content of `sweepstone/` becomes `submissions/G-0x733/`, holding `player.py`, `strategy.py`, and `weights.json`.

## 1. Set Up the Two Repositories

Clone your repository and the course repository side by side, set up the environment of the course with [uv](https://docs.astral.sh/uv/), and, to test your player locally, link your `sweepstone` directory into `submissions/`, under your GitHub handle, the same place where the instructors will copy it. For Ada, working in `~/repodir`:

```sh
cd ~/repodir
git clone https://github.com/G-0x733/ci26.git
git clone https://github.com/squillero/computational-intelligence.git
mkdir -p ci26/sweepstone
cd computational-intelligence/2026-27
uv sync
cd project-work
ln -s ~/repodir/ci26/sweepstone submissions/G-0x733
```

The result:

```text
~/repodir
├── ci26/                                    (Ada's repository)
│   └── sweepstone/
│       └── player.py
└── computational-intelligence/              (the course repository)
    └── 2026-27/
        └── project-work/
            └── submissions/
                ├── G-0x733 -> ~/repodir/ci26/sweepstone
                ├── jane-doe/                (an example player)
                ├── john-doe/                (an example player)
                └── squillero/               (Greedor the Collector)
```

Through the link, `sweepstone-cup.py` sees your files as `submissions/G-0x733/`, while they stay in your repository, where you commit and push them. The link is not part of the course repository: never commit it there, and add the line `/2026-27/project-work/submissions/G-0x733` (with your handle) to `computational-intelligence/.git/info/exclude` to keep `git status` clean. `git pull` in the course repository updates the framework and leaves the link alone.

On Windows, create the link in a Command Prompt, as an administrator or with the Developer Mode on, with `mklink /D submissions\G-0x733 C:\Users\ada\repodir\ci26\sweepstone`.

The players run in the environment of the course, on the free-threaded build of Python 3.14 (see [tournament.md](tournament.md#the-machine)). All the commands below run from `project-work`, in the course repository.

## 2. Write the Player

Write a file `player.py`, in your `sweepstone` directory, that defines a class named `Player`, derived from `sweepstone.Player` (see [package.md](package.md#the-player-class)). *Greedor the Collector* is a good place to start (see [greedor.md](greedor.md)): for Ada, `cp submissions/squillero/player.py submissions/G-0x733/`.

- Set the class attributes:
  - `NAME`: the name of your player, which identifies it in the competition and names the files of its results: up to 64 letters, digits, spaces, and `. _ + - ( )`, starting with a letter or a digit, and not ending with a space or a dot;
  - `AUTHOR`: your full name;
  - `POLITO_ID`: your ID number at Politecnico di Torino, such as `s123456`; a player without a valid one is rejected.
- Call `super().__init__()` in `__init__`, if you define it.
- Define both `game_start` and `play`, even if `game_start` does nothing.
- Use only the names of `sweepstone` that [package.md](package.md#what-a-submission-may-use) lists (see below for the other packages).
- Stay well within the limits of [tournament.md](tournament.md#the-rules): 2 seconds per move, 10 seconds for `game_start`, 30 seconds to load, 8 GiB of memory, one CPU. The competition machine may be slower than your laptop.

### What the Player May Import

The player may import only:

- the Python standard library;
- the names of `sweepstone` listed in [package.md](package.md#what-a-submission-may-use);
- the packages of the course environment, those listed in `pyproject.toml`, in the parent directory of `project-work`:
  - `icecream`
  - `jupyter`
  - `matplotlib`
  - `networkx`
  - `numpy`
  - `pytest`
  - `rich`
  - `scipy`
  - `tqdm`
  - `typer`
  - `z3-solver`
- any other module or package, as source files in your `sweepstone` directory.

> [!TIP]
> If you think another package could be of interest to all the students, contact the instructors as soon as possible: if it is added to the course environment, everybody can use it.

Nothing else can be installed for the competition: any other code the player uses, your own or not, must be in the submission, as source files in your `sweepstone` directory, next to `player.py`, which can import them; the player may also read data files of its directory. You are responsible for all the code of your submission, and the instructors may ask questions about it. Give your modules names that no other package uses: a module named `random.py`, for example, would hide the standard one.

## 3. Check the Player

```sh
uv run sweepstone-cup.py init
for i in {1..5}; do
    uv run sweepstone-cup.py prepare-deal --num-cards $((i * 10)) --discarded $(((i - 1) * 4))
done
uv run sweepstone-cup.py qualify
```

`init` writes the configuration, `sweepstone.json`, and `prepare-deal` adds a deal to the pool, in `deals/`: run them only once (see [sweepstone-cup.md](sweepstone-cup.md)). Then `qualify` plays each submission in `submissions/` against *Greedor the Collector*, on the 5 qualifying deals, and prints who qualifies, with the scores. A player that does not beat *Greedor the Collector*, or that forfeits on two deals, is excluded from the competition (see [tournament.md](tournament.md#scoring-the-project-work)).

`qualify` saves the qualifying games, and plays again only the submissions whose code changed, so run it again after each change to the player. If it shows your player as, say, `Chaos Monkey (conflict_0x5B7E1468)`, another submission in `submissions/` has the same `NAME` but different code: see [Teams](#teams).

> [!IMPORTANT]
> The results of the matches are stored by the signature of the code of the players, not by their `NAME`s: each new version of your player plays its matches again, from scratch, even if its `NAME` is the same.

What your player writes, such as `print` and `ic`, is shown only with `-vv`, as in `uv run sweepstone-cup.py qualify -vv`, in the log, under its `NAME` (see [package.md](package.md#what-the-players-write)).

To see the hidden cards while debugging, set `"debug": true` in `sweepstone.json` (see [package.md](package.md#sweepstonejson-the-configuration)), and set it back to `false` when done.

## 4. Push the Player

Commit the `sweepstone` directory in your repository, and push it to GitHub before the deadline. For Ada:

```sh
cd ~/repodir/ci26
git add sweepstone
git commit -m "Update the Sweepstone player"
git push
```

Whatever `sweepstone/` holds on GitHub at the deadline is your submission.

## Teams

Students who work in a team submit the same player, each in the `sweepstone` directory of their own repository. All the members must use **exactly the same `NAME`**, but each one their own `AUTHOR` and `POLITO_ID`: the submissions with the same `NAME` are one player in the competition. Apart from `AUTHOR` and `POLITO_ID`, the code must be the same: `qualify` compares the files of the code of the submissions with the same `NAME`, Python and data, such as `.json` or `.npy`, but not `README.md` or `.txt` notes, ignoring what editors may change on their own, such as blanks, tabs, indentation, line ends, and, in Python files, quotes and comments. If they differ, even by a line of code or a file that only one member has, they are not one player: each version plays on its own, and its `NAME` gets a tag computed from its code, such as `Chaos Monkey (conflict_0x5B7E1468)`. The same happens to two teams that choose the same `NAME`: choose one that no other team is likely to use, and do not keep the `NAME` of *Greedor the Collector*, or of any other player, if you copy it.

## Checklist

- [ ] Your course repository has a directory `sweepstone` at its top level, which the instructors will copy as `submissions/<github-handle>` to run the competition.
- [ ] `sweepstone/player.py` defines a class `Player`, derived from `sweepstone.Player`, that calls `super().__init__()`.
- [ ] `NAME`, `AUTHOR`, and `POLITO_ID` are set; in a team, `NAME` and the code are the same for all the members.
- [ ] Apart from the standard library and the packages listed above, everything the player imports or reads is in `sweepstone/`, and pushed with it.
- [ ] The player beats *Greedor the Collector*: to check, use `uv run sweepstone-cup.py qualify` (see [step 3](#3-check-the-player)).
