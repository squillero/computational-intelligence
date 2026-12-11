# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""The process that hosts a player, and the messages it exchanges."""

import importlib.util
import io
import os
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any

from .player import Player, Status

__all__ = ["AgentHost", "Reply", "Request", "Stats"]

METHODS = ("game_start", "play")


@dataclass(frozen=True)
class Request:
    """A call of a method of the player, from the MatchRunner."""

    method: str
    status: Status


@dataclass(frozen=True)
class Stats:
    """The execution statistics of a call, measured inside the AgentHost."""

    elapsed: float  # wall-clock time, in seconds
    cpu_time: float  # CPU time of the whole process, in seconds


@dataclass(frozen=True)
class Reply:
    """The outcome of a call, for the MatchRunner.

    `result` is what the method returned (the move, for `play`), and `error`
    describes the exception it raised, if any.
    """

    result: Any
    stats: Stats
    error: str | None = None


class AgentHost:
    """Hosts a `Player` in its own process and runs it for the MatchRunner.

    The AgentHost loads a submission, creates its `Player`, and replies with
    `(NAME, AUTHOR)`. Then, until it receives `None`, it calls the method of
    the player named in each `Request`, and returns a `Reply` with its result
    and its `Stats`. A method that raises an exception gets a `Reply` with an
    error, and the player is kept.

    The AgentHost does not enforce time limits: the MatchRunner does, and
    kills the whole process if a reply does not arrive in time.

    On Linux, before loading the submission, the AgentHost caps the memory
    its process may allocate (heap and other private writable memory, but not
    the shared libraries it loads). Beyond the cap, allocations fail, and the
    player gets a `MemoryError`. The cap can't be raised again by the player.
    It also pins the process to the CPUs it is given (its CPU affinity), and
    sizes the thread pools of numerical libraries to match.

    With an `output`, all that the process writes on the standard output and
    error, such as `print` and `ic`, even from compiled code, goes in that
    pipe instead of on the screen.

    Parameters
    ----------
    path : Path
        The Python file that defines the class `Player`.
    connection : Connection
        The AgentHost's end of the pipe to the MatchRunner.
    memory_limit : float | None
        The memory the process may allocate, in GiB; no limit if `None`.
    cpus : list[int] | None
        The CPUs the process may run on; no limit if `None`.
    output : Connection | None
        The write end of the pipe of the output of the process; on the screen
        if `None`.
    """

    def __init__(
        self,
        path: Path,
        connection: Connection,
        memory_limit: float | None = None,
        cpus: list[int] | None = None,
        output: Connection | None = None,
    ) -> None:
        self._path = path
        self._connection = connection
        self._memory_limit = memory_limit
        self._cpus = cpus
        self._output = output
        self._player: Player | None = None

    @staticmethod
    def run(
        path: Path,
        connection: Connection,
        memory_limit: float | None,
        cpus: list[int] | None,
        output: Connection | None = None,
    ) -> None:
        """Runs an AgentHost; the entry point of the process."""
        AgentHost(path, connection, memory_limit, cpus, output).serve()

    def serve(self) -> None:
        """Loads the player, then answers requests until it receives `None`."""
        if self._output is not None:
            _redirect_output(self._output)
        if sys.platform == "linux":
            if self._memory_limit is not None:
                _limit_memory(self._memory_limit)
            if self._cpus is not None:
                _limit_cpus(self._cpus)
        reply = self._call(self._load_player)
        self._send(reply)
        if reply.error is not None:
            return
        while (request := self._connection.recv()) is not None:
            assert request.method in METHODS, f"Unknown method: {request.method!r}"
            self._send(
                self._call(getattr(self._player, request.method), request.status)
            )

    def _load_player(self) -> tuple[str, str]:
        """Creates the `Player` of the submission; returns its NAME and AUTHOR."""

        # Helper packages live next to the submission
        sys.path.insert(0, str(self._path.parent))
        spec = importlib.util.spec_from_file_location(self._path.stem, self._path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)

        if not hasattr(module, "Player"):
            raise ValueError("No class Player: define a class named exactly `Player`")
        player = module.Player()
        if not isinstance(player, Player):
            raise TypeError(
                "Class Player is not derived from sweepstone.Player: use `class Player(sweepstone.Player)`"
            )
        if not getattr(player, "_initialized_by_framework", False):
            raise ValueError(
                "Class Player is not initialized: call `super().__init__()` in its `__init__`"
            )
        if not player.NAME or player.NAME == Player.NAME:
            raise ValueError("Class Player has no NAME: set the class attribute `NAME`")
        if not player.AUTHOR:
            raise ValueError(
                "Class Player has no AUTHOR: set the class attribute `AUTHOR` to your full name"
            )
        if not re.fullmatch(r"[sd]\d+", str(player.POLITO_ID)):
            raise ValueError(
                f"Class Player has an invalid POLITO_ID {player.POLITO_ID!r}: set the "
                "class attribute `POLITO_ID` to your ID number, such as 's123456'"
            )
        self._player = player
        return player.NAME, player.AUTHOR

    @staticmethod
    def _call(method: Callable, *args: Any) -> Reply:
        """Calls `method`, timing it and catching any exception."""
        start_time, start_cpu = time.perf_counter(), time.process_time()
        try:
            result, error = method(*args), None
        # Catch-all on purpose: whatever the player's code raises is reported
        # as its error, and loses the game, instead of killing the host
        except Exception as problem:  # noqa: BLE001
            result, error = None, f"{type(problem).__name__}: {problem}"
        stats = Stats(
            elapsed=time.perf_counter() - start_time,
            cpu_time=time.process_time() - start_cpu,
        )
        return Reply(result=result, stats=stats, error=error)

    def _send(self, reply: Reply) -> None:
        """Sends a reply to the MatchRunner."""
        try:
            self._connection.send(reply)
        # Catch-all on purpose: pickling a result can raise anything, from
        # the objects of the player's code
        except Exception as problem:  # noqa: BLE001
            # The result can't be pickled: send the problem instead
            self._connection.send(
                Reply(
                    result=None,
                    stats=reply.stats,
                    error=f"can't send the result: {problem!r}",
                )
            )


class _ConnectionWriter(io.RawIOBase):
    """A binary stream that sends what is written through a Connection."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def writable(self) -> bool:
        return True

    def write(self, data) -> int:  # noqa: ANN001
        data = bytes(data)
        if data:
            self._connection.send_bytes(data)
        return len(data)


def _redirect_output(output: Connection) -> None:
    """Sends the standard output and error of this process to `output`."""
    # On the file descriptors, not only on `sys.stdout` and `sys.stderr`, so
    # that the output of compiled code, and of the processes the player
    # starts, goes in the log too
    if sys.platform == "win32":
        # There, a Connection exposes an overlapped handle, not a file
        # descriptor: nothing can be dup2-ed on it, so the Python streams
        # send their bytes through the Connection instead
        for name in ("stdout", "stderr"):
            stream = getattr(sys, name)
            if stream is not None:
                stream.flush()
            setattr(
                sys,
                name,
                io.TextIOWrapper(
                    _ConnectionWriter(output), encoding="utf-8", errors="replace"
                ),
            )
    else:
        for stream, number in ((sys.stdout, 1), (sys.stderr, 2)):
            if stream is not None:
                stream.flush()
            os.dup2(output.fileno(), number)
        output.close()
    # Each line written at once, so that a process killed for its time loses
    # nothing
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(line_buffering=True)


def _limit_memory(limit_gib: float) -> None:
    """Caps the memory this process may allocate; Linux only."""

    # Not at the top: Windows has no `resource`
    import resource

    limit = int(limit_gib * 2**30)
    _, hard_limit = resource.getrlimit(resource.RLIMIT_DATA)
    if hard_limit != resource.RLIM_INFINITY:
        limit = min(limit, hard_limit)
    # Since Linux 4.7, RLIMIT_DATA covers the heap and all private writable
    # memory maps, so every allocation counts, from Python, NumPy, or PyTorch.
    # Unlike RLIMIT_AS, it ignores the shared libraries, which can take
    # gigabytes of address space without using memory.
    resource.setrlimit(resource.RLIMIT_DATA, (limit, limit))


def _limit_cpus(cpus: list[int]) -> None:
    """Pins this process, and the processes it starts, to `cpus`; Linux only."""
    os.sched_setaffinity(0, cpus)
    # The submission is not loaded yet: when it imports NumPy, PyTorch, ...
    # their thread pools get one thread per CPU available, not per CPU of the
    # machine
    for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[variable] = str(len(cpus))
