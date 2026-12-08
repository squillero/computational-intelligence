# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.


def _min_subset_sum(pool: set[int], target: int) -> set[int]:
    """Finds the smallest subset of `pool` that sums to `target`.

    Among the subsets of minimum size, returns the one with the smallest card
    (on a further tie, the one with the smallest second card, and so on), that
    is, the first one when the cards of each subset are listed in ascending
    order. Returns an empty set if no subset sums to `target`.

    The search exploits the fact that `pool` is a set: its values are distinct,
    so once all cards but one are picked, the last one can only be the value
    still missing, and a lookup in `pool` replaces a scan.
    """

    assert target > 0

    numbers = sorted(n for n in pool if n <= target)
    # prefix[i] is the sum of the i smallest numbers
    prefix = [0]
    for n in numbers:
        prefix.append(prefix[-1] + n)
    total = len(numbers)

    def pick(start: int, remainder: int, size: int) -> list[int] | None:
        """Picks `size` numbers from `numbers[start:]`, smallest first."""
        if size == 1:
            # The last number must be `remainder` itself, after those picked
            is_after = start == 0 or remainder > numbers[start - 1]
            return [remainder] if is_after and remainder in pool else None
        # Even the largest numbers are not enough
        if prefix[total] - prefix[total - size] < remainder:
            return None
        for i in range(start, total - size + 1):
            # Even the smallest numbers from here on are too much
            if prefix[i + size] - prefix[i] > remainder:
                return None
            if (rest := pick(i + 1, remainder - numbers[i], size - 1)) is not None:
                return [numbers[i]] + rest
        return None

    for size in range(1, total + 1):
        # The `size` smallest numbers are already too much
        if prefix[size] > target:
            break
        if (subset := pick(0, target, size)) is not None:
            return set(subset)
    return set()
