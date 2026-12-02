"""F3 算法測試：代入 F3_算法.md 第 1.3、2.2 節的示範值，並測邊界與 Unknown。

跑法：python -I -m unittest discover -s tools/tests -t .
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
        # F3_算法.md 1.3 情境 A：L0 86%、x 15% → 77%
        r = lltv_star(E, int(0.86e18), Fraction(15, 100))
        self.assertEqual(r.value, int(0.77e18))

    def test_doc_example_b(self):
        # 情境 B：L0 62.5%、x 5% → 62.5%（不用降）
        r = lltv_star(E, int(0.625e18), Fraction(5, 100))
        self.assertEqual(r.value, int(0.625e18))

    def test_strict_inequality(self):
        # l 必須嚴格小於 1 − x：x = 23% 時 1 − x = 77%，77% 不合格，退到 62.5%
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
    # 2.2 代入例：Q 6,475.79 NVDA、P ≈ 177.7 USDG、B_aff 628,074、S_aff 716,768、A 1,000 萬、b 1% → ≈ 114,155 USDG
    P = 1777 * 10**23  # 177.7 USDG/NVDA，Morpho 尺度 1e36 × 10^(6−18) = 1e24

    def test_doc_example(self):
        r = supply_cap(
            q_risk=6_475_79 * 10**16,
            price=self.P,
            b_aff=628_074 * 10**6,
            s_aff=716_768 * 10**6,
            a_total=10_000_000 * 10**6,
            b_ratio=Fraction(1, 100),
        )
        self.assertEqual(r.inputs["V_risk"], 628_074 * 10**6)  # 被 B_aff 封頂
        self.assertAlmostEqual(r.value / 1e6, 114_122.6, delta=50)  # 文件用 k≈0.876 四捨五入得 114,155

    def test_value_below_borrow_uses_value(self):
        r = supply_cap(10**18, self.P, 10**15, 10**15, 10**12, Fraction(1, 100))
        self.assertEqual(r.inputs["V_risk"], 177_700_000)  # 1 NVDA × 177.7 USDG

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


class Format(unittest.TestCase):
    def test_pct(self):
        self.assertEqual(pct(int(0.625e18)), "62.5%")
        self.assertEqual(pct(WAD), "100%")
        self.assertEqual(pct(0), "0%")


if __name__ == "__main__":
    unittest.main()
