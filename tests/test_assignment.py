import itertools
import random
import unittest

from scanpair.assignment import assign


class AssignmentTests(unittest.TestCase):
    def test_local_best_would_steal_the_only_valid_scan_for_another_row(self):
        scores = [[0.96, 0.92], [0.95, 0.2]]
        self.assertEqual(assign(scores, 0.7), [1, 0])

    def test_declining_every_edge_and_more_rows_than_columns(self):
        self.assertEqual(assign([[0.5], [0.5], [0.1]], 0.5), [None, None, None])
        self.assertEqual(assign([[0.8], [0.94], [0.72]], 0.5), [None, 0, None])
        self.assertEqual(assign([[], []], 0.2), [None, None])

    def test_random_small_rectangles_against_exhaustive_search(self):
        rng = random.Random(8831)
        for n, m in itertools.product(range(1, 5), repeat=2):
            for _ in range(12):
                scores = [[rng.random() for _ in range(m)] for _ in range(n)]
                chosen = assign(scores, 0.52)
                occupied = [k for k in chosen if k is not None]
                self.assertEqual(len(set(occupied)), len(occupied))

                def value(order, matrix=scores):
                    return sum(
                        max(0, matrix[i][j] - 0.52) for i, j in enumerate(order) if j is not None
                    )

                best = max(
                    value(order)
                    for order in itertools.product([None, *range(m)], repeat=n)
                    if all(order.count(k) <= 1 for k in range(m))
                )
                self.assertAlmostEqual(value(chosen), best)

    def test_illegal_scores_not_silently_ranked(self):
        for scores in ([[0.8], []], [[float("nan")]], [[float("inf")]], [[-0.1]]):
            with self.assertRaises(ValueError):
                assign(scores, 0.7)
