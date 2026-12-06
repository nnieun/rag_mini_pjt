import unittest

from eval.stats import cohen_kappa, interpret_kappa, proportion, wilson_interval


class WilsonTest(unittest.TestCase):
    def test_known_values(self):
        # 표준 예: 10번 중 8번 성공 -> [0.490, 0.943]
        self.assertEqual(wilson_interval(8, 10), (0.4902, 0.9433))
        low, high = wilson_interval(30, 30)
        self.assertEqual(high, 1.0)
        self.assertAlmostEqual(low, 0.8865, places=4)

    def test_zero_successes_has_positive_upper_bound(self):
        low, high = wilson_interval(0, 30)
        self.assertEqual(low, 0.0)
        self.assertGreater(high, 0.1)

    def test_edges(self):
        self.assertEqual(wilson_interval(0, 0), (0.0, 0.0))
        with self.assertRaises(ValueError):
            wilson_interval(5, 3)
        self.assertEqual(proportion(3, 4)["rate"], 0.75)


class KappaTest(unittest.TestCase):
    def test_perfect_and_chance_agreement(self):
        self.assertEqual(cohen_kappa([0, 1, 2, 2], [0, 1, 2, 2]), 1.0)
        self.assertEqual(cohen_kappa([1, 0, 1, 0], [1, 1, 0, 0]), 0.0)

    def test_textbook_binary_example(self):
        # 50문항: yes/yes 20, yes/no 5, no/yes 10, no/no 15 -> kappa 0.4
        a = ["y"] * 25 + ["n"] * 25
        b = ["y"] * 20 + ["n"] * 5 + ["y"] * 10 + ["n"] * 15
        self.assertAlmostEqual(cohen_kappa(a, b), 0.4, places=4)

    def test_quadratic_weights_penalise_far_disagreements_more(self):
        human = [0, 1, 2, 2, 1, 0, 2, 1]
        near = [0, 1, 2, 1, 1, 0, 2, 2]
        far = [0, 1, 2, 0, 1, 0, 2, 1]
        self.assertGreater(cohen_kappa(human, near, weights="quadratic"), cohen_kappa(human, far, weights="quadratic"))

    def test_validation_and_labels(self):
        with self.assertRaises(ValueError):
            cohen_kappa([1], [1, 2])
        self.assertEqual(interpret_kappa(0.72), "substantial")
        self.assertEqual(interpret_kappa(-0.1), "poor")
