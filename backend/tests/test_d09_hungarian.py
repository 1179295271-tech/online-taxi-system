"""Exact oracle on small matrices; no external optimization library."""

from decimal import Decimal
from itertools import product
from random import Random

import pytest

from app.modules.intelligent.hungarian import SCALE, assign, cost_units


def objective(matrix, choice):
    used = [c for c in choice if c is not None]
    assert len(set(used)) == len(used)
    cost = 0
    for row, column in zip(matrix, choice, strict=True):
        if column is not None:
            assert row[column] is not None
            cost += row[column]
    return -len(used), cost


def brute(matrix):
    choices = [[None] + [i for i, c in enumerate(row) if c is not None] for row in matrix]
    best = (0, 0)
    for columns in product(*choices):
        real = [c for c in columns if c is not None]
        if len(set(real)) == len(real):
            best = min(best, objective(matrix, columns))
    return best


def test_all_small_rectangles_against_exhaustive_assignment():
    rng = Random(42)
    for m, n in product(range(1, 6), range(6)):
        for _ in range(10):
            costs = [
                [rng.choice([None, None, 0, SCALE, rng.randrange(SCALE)]) for _ in range(n)]
                for _ in range(m)
            ]
            assert objective(costs, assign(costs)) == brute(costs)


def test_better_than_first_minimum_and_cardinality_before_cost():
    matrix = [[100000, 250000], [260000, 1000000]]
    assert objective(matrix, [0, 1]) == (-2, 1100000)
    assert objective(matrix, assign(matrix)) == (-2, 510000)
    assert assign([[0, SCALE], [SCALE, None]]) == [1, 0]
    assert assign([[7, 7], [7, 7], [7, 7]]) == [0, 1, None]
    assert assign([]) == []
    assert assign([[], []]) == [None, None]
    assert assign([[None] * 200 for _ in range(200)]) == [None] * 200


@pytest.mark.parametrize("bad", [[[1], []], [[1.1]], [[-1]], [[SCALE + 1]], [[0] * 201], [[]] * 201])
def test_input_bounds(bad):
    with pytest.raises(ValueError):
        assign(bad)


@pytest.mark.parametrize(
    ("inputs", "units"),
    [
        ((0, 0, 5, 0), 0),
        ((20000, 3600, 1, 18000), SCALE),
        ((10000, 0, 5, 0), 300000),
        ((0, 1800, 5, 0), 400000),
        ((0, 0, 1, 0), 150000),
        ((0, 0, 5, 7200), 150000),
        ((5000, 900, 3, 3600), 500000),
        ((2000, 360, 4, 0), 177500),
    ],
)
def test_fixed_weights(inputs, units):
    assert cost_units(*map(Decimal, inputs)) == units
