"""Minimum cost assignment with one extra rejection slot per reference page."""

from collections.abc import Sequence


def assign(similarity: Sequence[Sequence[float]], floor: float) -> list[int | None]:
    """Maximize the total similarity above the rejection floor, not match count.

    A rectangular Hungarian algorithm with rows <= columns. Each row can
    decline all real candidates at zero gain. Potentials are one-based and
    column zero is the start of the augmenting path.
    """
    if not 0 <= floor <= 1:
        raise ValueError("floor must be in [0, 1]")
    if not similarity:
        return []
    n, m = len(similarity), len(similarity[0])
    if any(len(row) != m or any(not 0 <= x <= 1 for x in row) for row in similarity):
        raise ValueError("Expected a rectangular unit-interval score matrix")
    columns = m + n
    u = [0.0] * (n + 1)
    v = [0.0] * (columns + 1)
    owner = [0] * (columns + 1)
    parent = [0] * (columns + 1)
    for row in range(1, n + 1):
        owner[0] = row
        j = 0
        distance = [float("inf")] * (columns + 1)
        seen = {0}
        while owner[j]:
            current = owner[j]
            delta, following = float("inf"), 0
            for k in range(1, columns + 1):
                if k in seen:
                    continue
                gain = similarity[current - 1][k - 1] - floor if k <= m else 0.0
                reduced = -gain - u[current] - v[k]
                if reduced < distance[k]:
                    distance[k] = reduced
                    parent[k] = j
                if distance[k] < delta:
                    delta, following = distance[k], k
            for k in range(columns + 1):
                if k in seen:
                    u[owner[k]] += delta
                    v[k] -= delta
                else:
                    distance[k] -= delta
            j = following
            seen.add(j)
        while j:
            previous = parent[j]
            owner[j] = owner[previous]
            j = previous
    selected: list[int | None] = [None] * n
    for j in range(1, m + 1):
        i = owner[j]
        if i and similarity[i - 1][j - 1] > floor:
            selected[i - 1] = j - 1
    return selected
