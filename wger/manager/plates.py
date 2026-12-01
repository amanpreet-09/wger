# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# wger Workout Manager is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Workout Manager.  If not, see <http://www.gnu.org/licenses/>.

"""
Barbell plate calculator: which plates go on each side of the bar to load a
target weight.
"""

# Standard Library
from collections import Counter
from dataclasses import dataclass
from decimal import (
    ROUND_DOWN,
    Decimal,
)


# Standard gym plates and bars
DEFAULT_PLATES = {
    'kg': [Decimal(p) for p in ('25', '20', '15', '10', '5', '2.5', '1.25')],
    'lb': [Decimal(p) for p in ('45', '35', '25', '10', '5', '2.5')],
}
DEFAULT_BAR = {'kg': Decimal('20'), 'lb': Decimal('45')}

# Plates are worked out in steps of 0.01 (kg or lb)
_STEP = Decimal('0.01')

# Upper limit for the target, so a request can't make the calculation huge
MAX_TARGET = Decimal('1000')


class PlateCalculatorError(ValueError):
    pass


@dataclass
class PlateResult:
    unit: str
    bar: Decimal
    target: Decimal

    per_side: list[Decimal]
    """The plates for ONE side of the bar, heaviest first"""

    achieved: Decimal
    """The total weight on the bar with these plates (bar included)"""

    @property
    def remainder(self) -> Decimal:
        """How much is missing to reach the target (0 for an exact match)"""
        return self.target - self.achieved

    @property
    def exact(self) -> bool:
        return self.remainder == 0

    def grouped(self) -> list[tuple[Decimal, int]]:
        """
        The plates of one side as (plate, count) pairs, e.g. [(20, 2), (5, 1)]
        """
        counts = Counter(self.per_side)
        return sorted(counts.items(), key=lambda item: item[0], reverse=True)

    def to_dict(self) -> dict:
        return {
            'unit': self.unit,
            'target': str(self.target),
            'bar': str(self.bar),
            'achieved': str(self.achieved),
            'remainder': str(self.remainder),
            'exact': self.exact,
            'plates_per_side': [str(p) for p in self.per_side],
            'grouped': [{'plate': str(p), 'count': c} for p, c in self.grouped()],
        }


def calculate_plates(
    target: Decimal | int | float | str,
    unit: str = 'kg',
    bar: Decimal | int | float | str | None = None,
    plates: list[Decimal] | None = None,
) -> PlateResult:
    """
    Works out the plates to load on each side of the bar.

    Uses the fewest possible plates. If the target can't be loaded exactly
    with the available plates, the closest weight *below* the target is used
    (lifters round down, never up), and the result says how much is missing.

    Each plate size is assumed to be available as often as needed.

    Example:
        calculate_plates(100)  ->  20 kg bar + 25, 15 on each side
    """
    if unit not in DEFAULT_PLATES:
        raise PlateCalculatorError(f'Unit must be one of {", ".join(DEFAULT_PLATES)}')

    target = _to_decimal(target, 'target')
    bar = DEFAULT_BAR[unit] if bar is None else _to_decimal(bar, 'bar')
    plates = DEFAULT_PLATES[unit] if plates is None else [_to_decimal(p, 'plate') for p in plates]

    if bar < 0:
        raise PlateCalculatorError('The bar weight cannot be negative')
    if target > MAX_TARGET:
        raise PlateCalculatorError(f'The target cannot be more than {MAX_TARGET}')
    if target < bar:
        raise PlateCalculatorError('The target is lighter than the bar')
    if not plates or any(p <= 0 for p in plates):
        raise PlateCalculatorError('Plates must be positive weights')

    # Work in whole steps of 0.01 so the maths is exact
    per_side = ((target - bar) / 2).quantize(_STEP, rounding=ROUND_DOWN)
    goal = int(per_side / _STEP)
    sizes = sorted({int(p.quantize(_STEP, rounding=ROUND_DOWN) / _STEP) for p in plates})
    sizes = [s for s in sizes if s > 0]
    if not sizes:
        raise PlateCalculatorError('Plates must be at least 0.01')

    # Dynamic programming ("coin change"): fewest[w] is the smallest number of
    # plates that weigh exactly w, last_plate[w] is the plate added to get there.
    # Unlike always taking the biggest plate, this also finds a solution for
    # unusual plate sets (e.g. 2 x 15 kg is better than 20 + 5 + 5 for 30 kg
    # if there are no 10 kg plates).
    unreachable = goal + 1
    fewest = [0] + [unreachable] * goal
    last_plate = [0] * (goal + 1)
    for weight in range(1, goal + 1):
        for size in sizes:
            if size > weight:
                break
            candidate = fewest[weight - size] + 1
            # "<=" prefers the heavier plate when two choices tie
            if candidate <= fewest[weight]:
                fewest[weight] = candidate
                last_plate[weight] = size

    # The closest loadable weight that is not above the goal
    best = next(w for w in range(goal, -1, -1) if fewest[w] != unreachable)

    side = []
    weight = best
    while weight > 0:
        side.append(Decimal(last_plate[weight]) * _STEP)
        weight -= last_plate[weight]
    side.sort(reverse=True)

    achieved = bar + 2 * Decimal(best) * _STEP
    return PlateResult(
        unit=unit,
        bar=_clean(bar),
        target=_clean(target),
        per_side=[_clean(p) for p in side],
        achieved=_clean(achieved),
    )


def _to_decimal(value, name: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (ArithmeticError, ValueError):
        raise PlateCalculatorError(f'The {name} must be a number') from None
    if not result.is_finite():
        raise PlateCalculatorError(f'The {name} must be a number')
    return result


def _clean(value: Decimal) -> Decimal:
    """Removes trailing zeros so 25.00 prints as 25 and 2.50 as 2.5"""
    normalized = value.normalize()
    return normalized.quantize(Decimal(1)) if normalized == normalized.to_integral() else normalized
