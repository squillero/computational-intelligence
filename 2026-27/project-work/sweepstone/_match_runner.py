# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Runs the two players of a match, each in its own AgentHost process."""

import logging
import multiprocessing
import os
import sys
import threading
from collections import defaultdict
from dataclasses import dataclass
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from pathlib import Path
from typing import Any, Self

from ._agent_host import AgentHost, Reply, Request
from ._game_manager import GlobalStatus
from ._logger import log_player_output
from ._logger import sweepstone_logger as logger
from ._options import Options
from .player import Move, Status

__all__ = ["MatchRunner", "check_submission", "max_parallel_matches"]

# A reply may take this much longer than the time limit to arrive, to make up
# for the time spent passing messages between processes
GRACE_TIME = 0.1

# The output of a player is shown in bursts: a burst ends when nothing more is
# written for this long
QUIET_TIME = 0.1


@dataclass
class _Host:
    """An AgentHost process, as the MatchRunner sees it."""

    process: BaseProcess
    connection: Connection
    # The thread that shows the output of the process, if any
    relay: threading.Thread | None = None


class MatchRunner:
    """Runs the two players of a match, each in its own AgentHost process.

    The MatchRunner spawns one AgentHost for each side. The GameManager sends
    it the `GlobalStatus`; the MatchRunner turns it into the `Status` seen by
    one player, forwards it to that player's AgentHost, and returns what the
    player answered. The `Stats` of each call are kept in `stats`.

    The MatchRunner enforces the `Timeouts` of the `Options`, and passes their
    memory limit to the AgentHosts, with the CPUs each one may run on (the two
    sides get different CPUs, if there are enough; matches run in parallel
    use different `slot`s, so that they get different CPUs too). A player whose `Stats`
    exceed the time limit fails the call. A player that does not reply in time, or whose
    process dies, has its AgentHost killed: it fails all the calls until the
    next game, when a new AgentHost with a new `Player` replaces it. If the new
    one cannot be started, the side fails all the calls until the end of the
    match.

    Parameters
    ----------
    paths : tuple[Path, Path]
        The submissions playing on side 0 and side 1.
    options : Options
        The options of the games, of which the MatchRunner uses the timeouts,
        the memory and CPU limits, and `debug`: with it, the `Status` includes what a
        player could not see in a real game, the discarded cards and the
        opponent's hand and captured cards.
    slot : int
        The number of the match among those run in parallel, from 0.
    labels : tuple[str, str] | None
        With them, what each side's AgentHost writes, such as `ic` and
        `print`, goes on the screen only with -vv, each line after the label
        of its side; without them, it goes on the screen as it is.

    Attributes
    ----------
    paths : tuple[Path, Path]
        The submissions playing on side 0 and side 1.
    names : list[str]
        The label of each side, if given; else the `NAME` of its player, or
        the name of its directory if it can't be loaded.
    stats : tuple[defaultdict[str, list[Stats]], ...]
        For each side, the `Stats` of each call, listed by method.

    Examples
    --------
    >>> paths = (Path("anarchic-ape/player.py"), Path("ascending-anvil/player.py"))
    >>> with MatchRunner(paths, options) as runner:
    ...     manager = GameManager(runner)
    ...     final_status = manager.play_game(deal, first=0)
    """

    def __init__(
        self,
        paths: tuple[Path, Path],
        options: Options | None = None,
        slot: int = 0,
        labels: tuple[str, str] | None = None,
    ) -> None:
        self.paths = (Path(paths[0]), Path(paths[1]))
        self.options = Options() if options is None else options
        self.slot = slot
        self.labels = (None, None) if labels is None else labels
        self.names = [path.parent.name for path in self.paths]
        self.stats = (defaultdict(list), defaultdict(list))
        # Why the last call of each side failed, if it did
        self.problems: list[str | None] = [None, None]
        self._hosts: list[_Host | None] = [None, None]
        self._is_disabled = [False, False]
        # Why a side is disabled, if it is
        self._start_problems: list[str | None] = [None, None]
        for side in (0, 1):
            self._start(side)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @property
    def pids(self) -> tuple[int | None, ...]:
        """The process ID of each AgentHost, or `None` if it is not running."""
        return tuple(host.process.pid if host else None for host in self._hosts)

    def game_start(self, global_status: GlobalStatus, side: int) -> bool:
        """Calls `game_start` of a player; returns whether it succeeded."""
        if self._hosts[side] is None and not self._is_disabled[side]:
            self._start(side)
        return self._call(side, "game_start", global_status)[0]

    def request_move(self, global_status: GlobalStatus, side: int) -> Move | None:
        """Calls `play` of a player; returns its move, or `None` if it failed."""
        is_successful, move = self._call(side, "play", global_status)
        return move if is_successful else None

    def close(self) -> None:
        """Stops both AgentHosts."""
        for side in (0, 1):
            self._stop(side)

    def make_status(self, global_status: GlobalStatus, side: int) -> Status:
        """Returns the game seen by the player on `side`."""
        opponent = 1 - side
        is_debug = self.options.debug
        return Status(
            table=set(global_status.table),
            hand=set(global_status.hand[side]),
            history=list(global_status.history),
            captured=set(global_status.captured[side]),
            deck=dict(global_status.deck),
            # Hidden in a real game
            discarded=set(global_status.discarded) if is_debug else None,
            opponent_hand=set(global_status.hand[opponent]) if is_debug else None,
            opponent_captured=(
                set(global_status.captured[opponent]) if is_debug else None
            ),
        )

    def _start(self, side: int) -> None:
        """Starts the AgentHost of a side; disables the side if it fails."""
        name = f"AgentHost-{side}"
        host, reply = _spawn(
            self.paths[side],
            self.options,
            side=side,
            slot=self.slot,
            name=name,
            label=self.labels[side],
        )
        if reply is None or reply.error is not None:
            problem = "no reply" if reply is None else reply.error
            logger.error("Can't start %s (%s)", self.paths[side], problem)
            _kill(host)
            self._is_disabled[side] = True
            self._start_problems[side] = f"can't start ({problem})"
            return
        # The label, the NAME in submissions.json, may differ from the NAME
        # of the code, as after a conflict
        self.names[side] = self.labels[side] or reply.result[0]
        self._hosts[side] = host

    def _stop(self, side: int) -> None:
        """Asks the AgentHost of a side to exit; kills it if it doesn't."""
        if (host := self._hosts[side]) is None:
            return
        try:
            host.connection.send(None)
        except OSError:
            pass
        host.process.join(timeout=1)
        _kill(host)
        self._hosts[side] = None

    def _call(
        self, side: int, method: str, global_status: GlobalStatus
    ) -> tuple[bool, Any]:
        """Calls a method of a player; returns whether it succeeded, and what."""

        if (host := self._hosts[side]) is None:
            self.problems[side] = (
                self._start_problems[side] or f"{method}(): no process"
            )
            return False, None
        # The fields of `Timeouts` are named after the methods
        time_limit = getattr(self.options.timeouts, method)
        request = Request(method, self.make_status(global_status, side))
        reply = _request(host, request, time_limit)
        if not isinstance(reply, Reply):
            # The AgentHost is stuck or dead: it won't answer the next call either
            _kill(host)
            self._hosts[side] = None
            problem = reply
        else:
            self.stats[side][method].append(reply.stats)
            problem = reply.error
            if problem is None and reply.stats.elapsed > time_limit:
                problem = (
                    f"took {reply.stats.elapsed:.3f} s, the limit is {time_limit} s"
                )
        if problem is not None:
            logger.warning("%s: %s() failed (%s)", self.names[side], method, problem)
            self.problems[side] = f"{method}(): {problem}"
            return False, None
        self.problems[side] = None
        return True, reply.result


def check_submission(
    path: Path,
    options: Options | None = None,
    slot: int = 0,
    label: str | None = None,
) -> tuple[str, str]:
    """Loads a submission in an AgentHost; returns the `NAME` and `AUTHOR`.

    The submission is loaded with the time, memory, and CPU limits of
    `options` (by default, `Options()`), on the CPUs of side 0 of `slot`.
    With a `label`, what it writes goes on the screen only with -vv, each line
    after the label.

    Raises
    ------
    RuntimeError
        If the submission can't be loaded.
    """

    options = Options() if options is None else options
    host, reply = _spawn(
        path, options, side=0, slot=slot, name="AgentHost-check", label=label
    )
    _kill(host)
    if reply is None:
        raise RuntimeError(f"no reply after {options.timeouts.load} s")
    if reply.error is not None:
        raise RuntimeError(reply.error)
    return reply.result


def _spawn(
    path: Path,
    options: Options,
    *,
    side: int,
    slot: int,
    name: str,
    label: str | None = None,
) -> tuple[_Host, Reply | None]:
    """Starts an AgentHost; returns it, with its first reply or `None`."""
    context = multiprocessing.get_context("spawn")
    connection, host_connection = context.Pipe()
    reader, output = (None, None) if label is None else context.Pipe(duplex=False)
    cpus = _choose_cpus(side, options.cpus, slot)
    process = context.Process(
        target=AgentHost.run,
        args=(path, host_connection, options.memory_limit, cpus, output),
        name=name,
        daemon=True,
    )
    process.start()
    # Without closing this copy, the MatchRunner can't tell when the AgentHost dies
    host_connection.close()
    host = _Host(process=process, connection=connection)
    if label is not None:
        # Likewise, the relay would never see the end of the output
        output.close()
        host.relay = threading.Thread(
            target=_relay, args=(reader, label), name=f"{name}-relay", daemon=True
        )
        host.relay.start()
    reply = _receive(host, options.timeouts.load)
    return host, reply if isinstance(reply, Reply) else None


def _choose_cpus(side: int, count: int | None, slot: int = 0) -> list[int] | None:
    """Returns the CPUs for the AgentHost of `side`, or `None` for no limit.

    Each side of each slot gets different CPUs, if there are enough of them.
    """

    # Only Linux can pin a process to some CPUs
    if count is None or not hasattr(os, "sched_getaffinity"):
        return None
    available = sorted(os.sched_getaffinity(0))
    if len(available) > 2 * count:
        # Leave the first CPU to the system and to the MatchRunner
        available = available[1:]
    first = (2 * slot + side) * count
    return [available[(first + i) % len(available)] for i in range(count)]


def max_parallel_matches(options: Options) -> int:
    """Returns how many matches can run in parallel, each on its own CPUs."""
    if hasattr(os, "sched_getaffinity"):
        num_cpus = len(os.sched_getaffinity(0))
    else:
        num_cpus = os.cpu_count() or 1
    # The first CPU is left to the system and to the MatchRunners
    return max(1, (num_cpus - 1) // (2 * (options.cpus or 1)))


def _request(host: _Host, request: Request, time_limit: float) -> Reply | str:
    """Sends a request; returns the reply, or why there is none."""
    try:
        host.connection.send(request)
    except OSError:
        return "the process died"
    return _receive(host, time_limit)


def _receive(host: _Host, time_limit: float) -> Reply | str:
    """Waits for a reply; returns it, or why there is none."""
    try:
        if not host.connection.poll(time_limit + GRACE_TIME):
            return f"no reply after {time_limit} s"
        return host.connection.recv()
    except EOFError, OSError:
        return "the process died"


def _kill(host: _Host) -> None:
    """Kills an AgentHost, if it is still running, and closes its pipe."""
    if host.process.is_alive():
        host.process.kill()
    host.process.join()
    host.connection.close()
    if host.relay is not None:
        # The rest of the output; a process the player started may keep the
        # pipe open, hence the timeout
        host.relay.join(timeout=1)


def _relay(reader: Connection, label: str) -> None:
    """Shows the output of an AgentHost with -vv, under `label`; drops it if not.

    The lines written in a burst, until the pipe is quiet for `QUIET_TIME`, are
    shown together, as one entry of the log.
    """

    with reader:
        pending = b""
        lines: list[bytes] = []
        while True:
            if lines and not reader.poll(QUIET_TIME):
                _show(label, lines)
                lines = []
            if not (chunk := _read(reader)):
                break
            *complete, pending = (pending + chunk).split(b"\n")
            lines += complete
        if pending:
            lines.append(pending)
        if lines:
            _show(label, lines)


def _read(reader: Connection) -> bytes:
    """Reads what is in the pipe, waiting for it; `b""` at its end."""
    try:
        if sys.platform == "win32":
            # There, the output arrives as messages (see `_redirect_output`)
            return reader.recv_bytes()
        return os.read(reader.fileno(), 2**16)
    except (OSError, EOFError):
        return b""


def _show(label: str, raws: list[bytes]) -> None:
    """Shows lines of a player with -vv, under `label`."""
    if logger.isEnabledFor(logging.DEBUG):
        log_player_output(
            label,
            (raw.decode("utf-8", errors="replace").removesuffix("\r") for raw in raws),
        )
