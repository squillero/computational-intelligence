# Sweepstone: the Submission

What to do, step by step, to take part in the competition: create your repository, write the player, check it, and push it to GitHub.

> [!IMPORTANT]
> The deadline is 168 hours (7 days) before the start of the official timeslot of the exam.

## Where the Submission Lives

Your submission is a GitHub repository of its own, named `sweepstone`: `https://github.com/<github-handle>/sweepstone`. In the course repository, `computational-intelligence`, it is the submodule `submissions/<github-handle>/`, which the instructors add with

```sh
git submodule add -f https://github.com/<github-handle>/sweepstone.git submissions/<github-handle>
```

and pull at the deadline, so that `sweepstone-cup.py` runs what your repository holds then.

> [!IMPORTANT]
> The repository **must be public at the deadline**: a private repository can't be added, and is no submission. While you work on it, before the deadline, you may keep it private.

For example, Ms. Ada Lovelace, whose GitHub handle is `G-0x733`, creates the repository `sweepstone`:

```text
https://github.com/G-0x733/sweepstone
├── player.py
├── strategy.py      (a module that player.py imports, if any)
├── weights.json     (a data file that player.py reads, if any)
└── README.md        (notes, if any)
```

At the deadline, the content of the repository becomes `submissions/G-0x733/`, holding `player.py`, `strategy.py`, `weights.json`, and `README.md`.

## 1. Set Up the Two Repositories

Create the repository `sweepstone` on GitHub, under your account: it may be private while you work, but it **must be public** at the deadline. Then clone the course repository, set up its environment with [uv](https://docs.astral.sh/uv/), and clone your own repository in `submissions/`, under your GitHub handle, the same place where the instructors will add it, with your handle in place of `STUDENT_HANDLE`:

```sh
git clone https://github.com/squillero/computational-intelligence.git
cd computational-intelligence/2026-27/project-work
uv sync
git clone https://github.com/STUDENT_HANDLE/sweepstone.git submissions/STUDENT_HANDLE
```

The result:

```text
computational-intelligence/                  (the course repository)
└── 2026-27/
    └── project-work/
        ├── submissions/
        │   ├── STUDENT_HANDLE/              ← YOUR REPOSITORY: STUDENT_HANDLE/sweepstone
        │   │   └── player.py
        │   ├── anarchic-ape/                (an example player)
        │   ├── anthropic-claude/            (an example player, written by Claude)
        │   ├── ascending-anvil/             (an example player)
        │   └── avid-accumulator/            (Greedor the Collector, the player to beat)
        └── seven-test-submissions/          (more players, to copy in submissions/)
```

`submissions/STUDENT_HANDLE` is a **repository of its own**, a clone of your `sweepstone`, inside the course repository, which ignores it: apart from the example players, `submissions/` is in the `.gitignore` of the course repository, so `git status` there stays clean, and `git pull` updates the framework and leaves your repository alone.

Work directly in `computational-intelligence/2026-27/project-work/submissions/STUDENT_HANDLE`: there, `git` commits to and pushes to your `sweepstone` on GitHub, not to the course repository. Commit and push as needed, and `git pull` there if a teammate pushed.

Keep `submissions/avid-accumulator`: *Greedor the Collector* is the player to beat, and `qualify` stops without it. To test your player against more opponents, copy those you need from `seven-test-submissions/` into `submissions/`, as in `cp -r seven-test-submissions/sleepy submissions/`, and delete them when done; a copy whose name starts with `_`, such as `submissions/_sleepy`, is ignored by `sweepstone-cup.py` (see [sweepstone-cup.md](sweepstone-cup.md#qualify)).

The players run in the environment of the course, on the free-threaded build of Python 3.14 (see [tournament.md](tournament.md#the-machine)). All the commands below run from `project-work`, in the course repository.

## 2. Write the Player

Write a file `player.py`, at the top level of your `sweepstone` repository, that defines a class named `Player`, derived from `sweepstone.Player` (see [package.md](package.md#the-player-class)). *Greedor the Collector* is a good place to start (see [greedor.md](greedor.md)): `cp submissions/avid-accumulator/player.py submissions/STUDENT_HANDLE/`.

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
- any other module or package, as source files in your `sweepstone` repository.

> [!TIP]
> If you think another package could be of interest to all the students, contact the instructors as soon as possible: if it is added to the course environment, everybody can use it.

Nothing else can be installed for the competition: any other code the player uses, your own or not, must be in the submission, as source files in your `sweepstone` repository, next to `player.py`, which can import them; the player may also read data files of its directory. You are responsible for all the code of your submission, and the instructors may ask questions about it. Give your modules names that no other package uses: a module named `random.py`, for example, would hide the standard one.

## 3. Check the Player

```sh
uv run sweepstone-cup.py init
for i in {1..5}; do
    uv run sweepstone-cup.py prepare-deal --num-cards $((i * 10)) --discarded $(((i - 1) * 4))
done
uv run sweepstone-cup.py qualify
```

`init` writes the configuration, `sweepstone.json`, and `prepare-deal` adds a deal to the pool, in `deals/`: run them only once (see [sweepstone-cup.md](sweepstone-cup.md)). Then `qualify` plays each submission in `submissions/` against *Greedor the Collector*, on the 5 qualifying deals, and prints who qualifies, with the scores. A player that does not beat *Greedor the Collector*, or that forfeits on two deals, is excluded from the competition (see [tournament.md](tournament.md#scoring-the-project-work)).

> [!TIP]
> Begin with an easier target: *Chaos Monkey*, in `submissions/anarchic-ape`, plays at random. Write a second configuration, `chaos.json`, in which it is the player to beat, and qualify against it, on the same deals:
>
> ```sh
> uv run sweepstone-cup.py init -c chaos.json --qualifier "Chaos Monkey"
> uv run sweepstone-cup.py qualify -c chaos.json
> ```
>
> Run `init` only once; then `qualify -c chaos.json` after each change to the player. When your player beats *Chaos Monkey*, go back to *Greedor the Collector*, with `uv run sweepstone-cup.py qualify`. Each `qualify` rewrites `deals/submissions.json`, the list of who qualified, against its own player to beat.

`qualify` saves the qualifying games, and plays again only the submissions whose code changed, so run it again after each change to the player. If it shows your player as, say, `Chaos Monkey (conflict_0x5B7E1468)`, another submission in `submissions/` has the same `NAME` but different code: see [Teams](#teams).

> [!IMPORTANT]
> The results of the matches are stored by the signature of the code of the players, not by their `NAME`s: each new version of your player plays its matches again, from scratch, even if its `NAME` is the same.

What your player writes, such as `print` and `ic`, is shown only with `-vv`, as in `uv run sweepstone-cup.py qualify -vv`, in the log, under its `NAME` (see [package.md](package.md#what-the-players-write)).

To see the hidden cards while debugging, set `"debug": true` in `sweepstone.json` (see [package.md](package.md#sweepstonejson-the-configuration)), and set it back to `false` when done.

## 4. Push the Player

Commit the player in your repository, and push it to GitHub before the deadline:

```sh
cd submissions/STUDENT_HANDLE
git add player.py
git commit -m "Update the Sweepstone player"
git push
```

Whatever the default branch of your repository holds on GitHub at the deadline is your submission: the instructors pull it then, and the commits pushed later don't count.

## Teams

Students who work in a team submit the same player, each in their own `sweepstone` repository. All the members must use **exactly the same `NAME`**, but each one their own `AUTHOR` and `POLITO_ID`: the submissions with the same `NAME` are one player in the competition. Apart from `AUTHOR` and `POLITO_ID`, the code must be the same: `qualify` compares the files of the code of the submissions with the same `NAME`, Python and data, such as `.json` or `.npy`, but not `README.md` or `.txt` notes, ignoring what editors may change on their own, such as blanks, tabs, indentation, line ends, and, in Python files, quotes and comments. If they differ, even by a line of code or a file that only one member has, they are not one player: each version plays on its own, and its `NAME` gets a tag computed from its code, such as `Chaos Monkey (conflict_0x5B7E1468)`. The same happens to two teams that choose the same `NAME`: choose one that no other team is likely to use, and do not keep the `NAME` of *Greedor the Collector*, or of any other player, if you copy it.

## Checklist

- [ ] You have a GitHub repository named `sweepstone`, **public** at the deadline, `https://github.com/<github-handle>/sweepstone`, which the instructors will add as `submissions/<github-handle>` to run the competition.
- [ ] `player.py`, at the top level of the repository, defines a class `Player`, derived from `sweepstone.Player`, that calls `super().__init__()`.
- [ ] `NAME`, `AUTHOR`, and `POLITO_ID` are set; in a team, `NAME` and the code are the same for all the members.
- [ ] Apart from the standard library and the packages listed above, everything the player imports or reads is in the repository, and pushed to GitHub.
- [ ] The player beats *Greedor the Collector*: to check, use `uv run sweepstone-cup.py qualify` (see [step 3](#3-check-the-player)).
