"""D09: deterministic minimum-cost, maximum-cardinality bipartite matching."""

from decimal import ROUND_HALF_UP, Decimal

SCALE = 1_000_000
MAX_BATCH = 200
ALGORITHM = "D09_HUNGARIAN_V1"
WEIGHT_VERSION = "pickup-30-40-rating-15-load-15-v1"


def cost_units(distance_m: Decimal, duration_s: Decimal, rating: Decimal, load_s: Decimal) -> int:
    """Round once, after summing the four fixed-scale terms. Load is in seconds."""
    if min(distance_m, duration_s, load_s) < 0 or not 1 <= rating <= 5:
        raise ValueError("Invalid pickup cost inputs")
    cost = (
        30 * min(distance_m / 10_000, 1)
        + 40 * min(duration_s / 1_800, 1)
        + 15 * (5 - rating) / 4
        + 15 * min(load_s / 7_200, 1)
    )
    return int((cost * (SCALE // 100)).to_integral_value(rounding=ROUND_HALF_UP))


def assign(costs: list[list[int | None]]) -> list[int | None]:
    """Return a driver index or wait for each order. None in the input forbids a pair.

    The square (m+n) formulation has n identical zero-cost dummy rows. Any assignment
    of the real rows can be completed with those rows for free, so solve only the
    real rows against all n+m columns. Hungarian shortest augmenting paths, O(m²K).
    """
    m = len(costs)
    if not m:
        return []
    n = len(costs[0])
    if max(m, n) > MAX_BATCH or any(len(row) != n for row in costs):
        raise ValueError("Expected a rectangular matrix of at most 200 x 200")
    if any(v is not None and (type(v) is not int or not 0 <= v <= SCALE) for row in costs for v in row):
        raise ValueError("Expected integer cost units or None")
    if not n:
        return [None] * m
    k = n + m
    wait = (m + 1) * SCALE
    forbidden = (m + 1) * wait + (m + 1) * SCALE
    matrix = [[0] + [forbidden if v is None else v for v in row] + [wait] * m for row in costs]
    # Column 0 is the root of the alternating tree. All other indices are 1-based.
    u, v = [0] * (m + 1), [0] * (k + 1)
    owner, prev = [0] * (k + 1), [0] * (k + 1)
    infinity = forbidden * (m + 1)
    for root in range(1, m + 1):
        owner[0] = root
        current = 0
        slack = [infinity] * (k + 1)
        used = [False] * (k + 1)
        while owner[current]:
            used[current] = True
            i = owner[current]
            row = matrix[i - 1]
            delta, target = infinity, 0
            for j in range(1, k + 1):
                if used[j]:
                    continue
                reduced = row[j] - u[i] - v[j]
                if reduced < slack[j]:
                    slack[j], prev[j] = reduced, current
                # Prefer a free column on equal slack, then the first in canonical order.
                if slack[j] < delta or (slack[j] == delta and owner[target] and not owner[j]):
                    delta, target = slack[j], j
            for j in range(k + 1):
                if used[j]:
                    u[owner[j]] += delta
                    v[j] -= delta
                else:
                    slack[j] -= delta
            current = target
        while current:
            parent = prev[current]
            owner[current] = owner[parent]
            current = parent
    result: list[int | None] = [None] * m
    for j in range(1, n + 1):
        if owner[j]:
            result[owner[j] - 1] = j - 1
    return result
