# *Greedor the Collector*

*Greedor the Collector*, in `submissions/avid-accumulator/player.py`, is an example player: on each turn, it plays the card whose capture is worth the most points, and the smallest such card in case of a tie.

```python
from icecream import ic

import sweepstone


class Player(sweepstone.Player):
    NAME = "Greedor the Collector"
    AUTHOR = "Giovanni Squillero"
    POLITO_ID = "d3584"

    def __init__(self) -> None:
        super().__init__()

    def game_start(self, status: sweepstone.Status) -> None:
        ic()

    def play(self, status: sweepstone.Status) -> int:
        """Plays the smallest card that yields the highest-value capture."""

        points = {
            card: (
                sum(
                    status.deck[c]
                    for c in sweepstone.determine_capture(status.table, card)
                ),
                -card,
            )
            for card in status.hand
        }
        return max(points, key=lambda k: points[k])
```

A player must beat *Greedor the Collector* to take part in the competition (see [tournament.md](tournament.md#scoring-the-project-work)). `uv run sweepstone-cup.py qualify` plays each submission in `submissions/` against it, as in the qualification, and lists those that qualify, once the configuration and the deals are ready (see [submission.md](submission.md#3-check-the-player)).
