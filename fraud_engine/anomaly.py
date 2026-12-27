"""Small deterministic Isolation Forest (standard library only).

It answers one question the rules cannot: "how unusual is this transfer compared with the
rest of the file?". City, channel and account age are deliberately not features.
"""

from __future__ import annotations

import math
import random

TREES = 80
SAMPLE = 256
SEED = 2027


def _path_norm(n: int) -> float:
    """Average path length of an unsuccessful BST search over n points."""
    if n <= 1:
        return 0.0
    if n == 2:
        return 1.0
    return 2.0 * (math.log(n - 1) + 0.5772156649) - 2.0 * (n - 1) / n


def _grow(points: list[list[float]], depth: int, limit: int, rng: random.Random):
    if depth >= limit or len(points) <= 1:
        return depth + _path_norm(len(points))
    ranges = []
    for f in range(len(points[0])):
        values = [p[f] for p in points]
        lo, hi = min(values), max(values)
        if hi > lo:
            ranges.append((f, lo, hi))
    if not ranges:
        return depth + _path_norm(len(points))
    f, lo, hi = rng.choice(ranges)
    cut = rng.uniform(lo, hi)
    left = [p for p in points if p[f] < cut]
    right = [p for p in points if p[f] >= cut]
    return f, cut, _grow(left, depth + 1, limit, rng), _grow(right, depth + 1, limit, rng)


def isolation_scores(points: list[list[float]]) -> list[float]:
    """Return an anomaly score per point: about 0.5 is ordinary, towards 1.0 is isolated."""
    n = len(points)
    if n < 20:  # too little data to say what "ordinary" is
        return [0.0] * n
    rng = random.Random(SEED)
    size = min(SAMPLE, n)
    limit = math.ceil(math.log2(size))
    trees = [_grow(rng.sample(points, size), 0, limit, rng) for _ in range(TREES)]
    norm = _path_norm(size)

    scores = []
    for p in points:
        total = 0.0
        for node in trees:
            while isinstance(node, tuple):
                node = node[2] if p[node[0]] < node[1] else node[3]
            total += node
        scores.append(2.0 ** (-(total / TREES) / norm))
    return scores
