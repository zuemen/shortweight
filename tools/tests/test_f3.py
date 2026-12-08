"""F3 formula tests: the worked examples in sections 1.3 and 2.2 of the F3 method notes, plus edge cases and Unknown.

Run: python -I -m unittest discover -s tools/tests -p "test_*.py"
"""
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shortweight_f3 import WAD, lltv_star, pct, supply_cap  # noqa: E402

E = [0, int(0.385e18), int(0.625e18), int(0.77e18), int(0.86e18), int(0.915e18), int(0.945e18), int(0.965e18), int(0.98e18)]


class LltvStar(unittest.TestCase):
    def test_doc_example_a(self):
        # method notes 1.3, case A: L0 86%, x 15% -> 77%
        r = lltv_star(E, int(0.86e18), Fraction(15, 100))
        self.assertEqual(r.value, int(0.77e18))

    def test_doc_example_b(self):
        # case B: L0 62.5%, x 5% -> 62.5% (no cut needed)
        r = lltv_star(E, int(0.625e18), Fraction(5, 100))
        self.assertEqual(r.value, int(0.625e18))

    def test_strict_inequality(self):
        # l must be strictly below 1 - x: at x = 23%, 1 - x = 77%, so 77% fails and 62.5% is chosen
        r = lltv_star(E, int(0.86e18), Fraction(23, 100))
        self.assertEqual(r.value, int(0.625e18))

    def test_never_above_l0(self):
        r = lltv_star(E, int(0.385e18), Fraction(0))
        self.assertEqual(r.value, int(0.385e18))

    def test_zero_lltv_is_valid_member(self):
        r = lltv_star(E, int(0.5e18), Fraction(99, 100))
        self.assertEqual(r.value, 0)

    def test_empty_set_is_unknown(self):
        r = lltv_star([int(0.9e18)], int(0.86e18), Fraction(5, 100))
        self.assertIsNone(r.value)
        self.assertIn("no enabled LLTV", r.reason)

    def test_unknown_inputs(self):
        self.assertIsNone(lltv_star(None, int(0.86e18), Fraction(5, 100)).value)
        self.assertIsNone(lltv_star(E, None, Fraction(5, 100)).value)
        self.assertIsNone(lltv_star(E, int(0.86e18), None).value)
        self.assertIsNone(lltv_star(E, int(0.86e18), Fraction(1)).value)


class SupplyCap(unittest.TestCase):
    # 2.2 worked example: Q 6,475.79 NVDA, P ~ 177.7 USDG, B_aff 628,074, S_aff 716,768, A 10M, b 1% -> ~114,155 USDG
    P = 1777 * 10**23  # 177.7 USDG/NVDA; Morpho scale 1e36 × 10^(6-18) = 1e24

    def test_doc_example(self):
        r = supply_cap(
            q_risk=6_475_79 * 10**16,
            price=self.P,
            b_aff=628_074 * 10**6,
            s_aff=716_768 * 10**6,
            a_total=10_000_000 * 10**6,
            b_ratio=Fraction(1, 100),
        )
        self.assertEqual(r.inputs["V_risk"], 628_074 * 10**6)  # capped by B_aff
        self.assertEqual(r.inputs["boundBy"], "B_aff")
        self.assertAlmostEqual(r.value / 1e6, 114_122.6, delta=50)  # the notes round k to 0.876 and get 114,155

    def test_value_below_borrow_uses_value(self):
        r = supply_cap(10**18, self.P, 10**15, 10**15, 10**12, Fraction(1, 100))
        self.assertEqual(r.inputs["V_risk"], 177_700_000)  # 1 NVDA × 177.7 USDG
        self.assertEqual(r.inputs["boundBy"], "Q_risk")

    def test_unknown_when_input_missing(self):
        for i in range(6):
            args = [10**18, self.P, 10**12, 10**12, 10**12, Fraction(1, 100)]
            args[i] = None
            self.assertIsNone(supply_cap(*args).value)

    def test_zero_supply_unknown(self):
        self.assertIsNone(supply_cap(10**18, self.P, 10**12, 0, 10**12, Fraction(1, 100)).value)

    def test_zero_risk_unknown(self):
        r = supply_cap(0, self.P, 10**12, 10**12, 10**12, Fraction(1, 100))
        self.assertIsNone(r.value)
        self.assertIn("V_risk is 0", r.reason)

    def test_monotonic_in_b(self):
        a = supply_cap(10**18, self.P, 10**12, 10**12, 10**13, Fraction(1, 100)).value
        b = supply_cap(10**18, self.P, 10**12, 10**12, 10**13, Fraction(2, 100)).value
        self.assertEqual(b, 2 * a)


    def test_tie_is_bound_by_q_risk(self):
        r = supply_cap(10**18, self.P, 177_700_000, 10**12, 10**12, Fraction(1, 100))
        self.assertEqual(r.inputs["boundBy"], "Q_risk")


class Format(unittest.TestCase):
    def test_pct(self):
        self.assertEqual(pct(int(0.625e18)), "62.5%")
        self.assertEqual(pct(WAD), "100%")
        self.assertEqual(pct(0), "0%")


if __name__ == "__main__":
    unittest.main()
