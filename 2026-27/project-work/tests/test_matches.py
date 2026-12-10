# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""Tests how the matches are saved in the deals, and played only once."""

import json
import logging
from pathlib import Path

import pytest

from sweepstone._deals import find_deals, prepare_deal
from sweepstone._matches import (
    RESULTS_FILE,
    complete_rounds,
    deal_number,
    game_number,
    play_matches,
)
from sweepstone._options import Options, Timeouts

PLAYERS = Path(__file__).parent / "players"
ALPHA, BETA = "Alpha", "Beta"
OPTIONS = Options(timeouts=Timeouts(load=10, game_start=5, play=5))


@pytest.fixture
def deals(tmp_path: Path) -> Path:
    """One deal of 10 cards, in `tmp_path/deals`."""
    deals_dir = tmp_path / "deals"
    prepare_deal(Options(num_cards=10, discarded=2, seed=1), 1, deals_dir)
    return deals_dir


def test_complete_rounds() -> None:
    def games(*rounds: int) -> list[dict]:
        return [{"round": number} for number in rounds]

    assert complete_rounds(games()) == 0
    assert complete_rounds(games(0, 0, 1, 1)) == 2
    # Only from the first, and only with both games
    assert complete_rounds(games(0, 0, 1)) == 1
    assert complete_rounds(games(1, 1)) == 0


def test_matches_are_played_only_once(deals: Path) -> None:
    renamed = f"{ALPHA} (conflict_0x47A30E10)"
    paths = {name: PLAYERS / "smallest.py" for name in (ALPHA, BETA, renamed)}
    # The sides follow the signatures, not the NAMEs: Beta is side 0
    signatures = {ALPHA: "b", BETA: "a"}
    path = deals / "000" / RESULTS_FILE

    def play(rounds: int, pair: tuple[str, str] = (ALPHA, BETA), **codes: str) -> dict:
        [result] = play_matches(
            [pair], find_deals(deals), paths, OPTIONS, 1, signatures | codes, rounds
        )
        return result

    def saved() -> list[dict]:
        return json.loads(path.read_text(encoding="utf-8"))["matches"]

    first = play(1)
    assert first["players"] == [ALPHA, BETA]
    [match] = saved()
    assert match["signatures"] == ["a", "b"]
    assert [game["round"] for game in match["games"]] == [0, 0]
    assert [game["first"] for game in match["games"]] == [0, 1]
    assert [game["first"] for game in first["games"]] == [BETA, ALPHA]
    before = path.stat().st_mtime_ns

    # Already played: not played again
    assert play(1)["games"] == first["games"]
    assert path.stat().st_mtime_ns == before

    # More rounds: only those it lacks are played, and added
    more = play(3)
    assert [game["round"] for game in more["games"]] == [0, 0, 1, 1, 2, 2]
    assert more["games"][:2] == first["games"]
    [match] = saved()
    assert len(match["games"]) == 6
    # The times of the moves of all the games, the first ones included
    assert match["move_times"][1]["count"] == 3 * first["move_times"][ALPHA]["count"]
    before = path.stat().st_mtime_ns

    # Fewer rounds: nothing is played, and only the first rounds are returned
    assert play(2)["games"] == more["games"][:4]
    assert path.stat().st_mtime_ns == before

    # The same code under another NAME: its games, by its new NAME, unplayed
    again = play(1, (renamed, BETA), **{renamed: "b"})
    assert path.stat().st_mtime_ns == before
    assert again["players"] == [renamed, BETA]
    assert [game["scores"][renamed] for game in again["games"]] == [
        game["scores"][ALPHA] for game in first["games"]
    ]

    # Another code under the same NAME: another match, played from the first
    # round; the old one is kept
    play(1, **{BETA: "c"})
    assert [match["signatures"] for match in saved()] == [["a", "b"], ["b", "c"]]
    assert [game["round"] for game in saved()[1]["games"]] == [0, 0]


def test_invalid_results_file_is_reported(deals: Path) -> None:
    paths = {ALPHA: PLAYERS / "smallest.py", BETA: PLAYERS / "smallest.py"}
    (deals / "000" / RESULTS_FILE).write_text('{"games": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid results in .*: delete the file"):
        play_matches(
            [(ALPHA, BETA)],
            find_deals(deals),
            paths,
            OPTIONS,
            1,
            {ALPHA: "a", BETA: "b"},
        )


def test_forfeits_are_saved_with_their_reasons(deals: Path) -> None:
    # Out of debug mode, the peeker raises an exception at its first move
    paths = {ALPHA: PLAYERS / "peeker.py", BETA: PLAYERS / "smallest.py"}
    [result] = play_matches(
        [(ALPHA, BETA)], find_deals(deals), paths, OPTIONS, 1, {ALPHA: "a", BETA: "b"}
    )
    reason = "play(): ValueError: can't see the hidden cards"
    assert [game["reasons"] for game in result["games"]] == [{ALPHA: reason}] * 2
    [match] = json.loads((deals / "000" / RESULTS_FILE).read_text())["matches"]
    assert [game["reasons"] for game in match["games"]] == [[reason, None]] * 2
    assert [game["forfeited"] for game in match["games"]] == [[0]] * 2


@pytest.mark.parametrize(
    ("pair", "signatures"),
    [
        (("Alpha", "Alpha"), {"Alpha": "a"}),
        # The same code, under another NAME
        (("Alpha", "Beta"), {"Alpha": "a", "Beta": "a"}),
    ],
)
def test_a_player_never_plays_against_itself(
    tmp_path: Path, pair: tuple[str, str], signatures: dict[str, str]
) -> None:
    with pytest.raises(ValueError, match="never plays against itself"):
        play_matches([pair], [tmp_path], {}, Options(), 1, signatures)
    assert not list(tmp_path.iterdir())


def test_the_deals_are_numbers_in_the_messages(
    deals: Path, caplog: pytest.LogCaptureFixture
) -> None:
    numbers = [deal_number(d) for d in ("000", "007", "120", "x")]
    assert numbers == ["0", "7", "120", "x"]
    # Two games a round
    games = [(0, 0), (0, 1), (1, 0), (1, 1), (13, 1)]
    assert [game_number(*g) for g in games] == [1, 2, 3, 4, 28]
    paths = {name: PLAYERS / "smallest.py" for name in (ALPHA, BETA)}
    with caplog.at_level(logging.DEBUG, logger="sweepstone"):
        [result] = play_matches(
            [(ALPHA, BETA)],
            find_deals(deals),
            paths,
            OPTIONS,
            1,
            {ALPHA: "a", BETA: "b"},
        )
    messages = [r.getMessage() for r in caplog.records]
    # When the match starts, and after each game, with its score
    assert f"Starting deal 0: {ALPHA} vs. {BETA}" in messages
    scores = [m for m in messages if m.startswith("Deal 0")]
    assert len(scores) == len(result["games"]) == 2
    # The game by its number, the player that moved first on the left
    for message, game, number in zip(scores, result["games"], (1, 2)):
        first = game["first"]
        [second] = {ALPHA, BETA} - {first}
        mine, theirs = game["scores"][first], game["scores"][second]
        assert message == f"Deal 0.{number}: {first} {mine} - {theirs} {second}"
    assert {game["first"] for game in result["games"]} == {ALPHA, BETA}
    # Already played: not started, but the results are shown all the same
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="sweepstone"):
        play_matches(
            [(ALPHA, BETA)],
            find_deals(deals),
            paths,
            OPTIONS,
            1,
            {ALPHA: "a", BETA: "b"},
        )
    records = [(r.getMessage(), r.levelno) for r in caplog.records]
    [skipped] = [r for r in records if r[0].startswith("Not starting deal 0: ")]
    assert skipped[0].startswith(
        f"Not starting deal 0: {ALPHA} vs. {BETA} (played on 20"
    )
    assert skipped[1] == logging.DEBUG
    assert not [r for r in records if r[0].startswith("Starting deal")]
    results = [r for r in records if r[0].startswith("Deal 0")]
    assert results == [(message, logging.INFO) for message in scores]
