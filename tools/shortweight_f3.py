"""F3：建議 LLTV 與建議 supply cap（算法見 docs/supply-cap-method.md）。

所有金額用整數最小單位計算（代幣 18 位、USDG 6 位），比例用 Fraction，避免浮點誤差。
讀不到的輸入一律回傳 Unknown（value=None）並附原因，不用預設值補。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction

WAD = 10**18
ORACLE_PRICE_SCALE = 10**36  # Morpho Blue：擔保品價值（借出幣最小單位）= 數量 × price ÷ 1e36


@dataclass
class Out:
    """一個輸出數字：value 為 None 代表 Unknown，reason 寫原因；formula 是報告頁要顯示的一行算式。"""

    value: object
    formula: str = ""
    reason: str = ""
    inputs: dict = field(default_factory=dict)


def lltv_star(enabled: list[int] | None, l0: int | None, x: Fraction | None) -> Out:
    """LLTV* = max{ l ∈ E : l ≤ L0 且 l < 1 − x }。E、L0 以 1e18 為 100%。"""
    if enabled is None:
        return Out(None, reason="enabled LLTV set unreadable")
    if l0 is None:
        return Out(None, reason="current market LLTV unreadable")
    if x is None:
        return Out(None, reason="burn scenario x not set")
    if not (0 <= x < 1):
        return Out(None, reason="x must be in [0, 1)")
    limit = Fraction(WAD) * (1 - x)  # l 必須「嚴格小於」這個值
    ok = [l for l in enabled if l <= l0 and Fraction(l) < limit]
    if not ok:
        return Out(None, reason="no enabled LLTV satisfies l < 1 − x", inputs={"L0": l0, "x": str(x)})
    v = max(ok)
    return Out(
        v,
        formula=f"max{{ l in E : l <= {pct(l0)} and l < 1 - {pct_frac(x)} }} = {pct(v)}",
        inputs={"E": sorted(enabled), "L0": l0, "x": str(x)},
    )


def supply_cap(
    q_risk: int | None,
    price: int | None,
    b_aff: int | None,
    s_aff: int | None,
    a_total: int | None,
    b_ratio: Fraction | None,
) -> Out:
    """V_risk = min(Q_risk × P, B_aff)；k = V_risk ÷ S_aff；S_cap = b × A ÷ k。

    q_risk：受影響擔保品數量（代幣最小單位）；price：Morpho 預言機 price()（1e36 尺度）；
    b_aff、s_aff、a_total：借出幣最小單位（USDG 為 6 位）；b_ratio：可承受壞帳比例。
    """
    names = {"Q_risk": q_risk, "P": price, "B_aff": b_aff, "S_aff": s_aff, "A": a_total, "b": b_ratio}
    for k, v in names.items():
        if v is None:
            return Out(None, reason=f"{k} unreadable")
    if s_aff == 0:
        return Out(None, reason="S_aff is 0 (no supply in affected markets)")
    value_at_risk = Fraction(q_risk) * price / ORACLE_PRICE_SCALE
    v_risk = min(value_at_risk, Fraction(b_aff))
    if v_risk == 0:
        return Out(None, reason="V_risk is 0 in this scenario, so the formula gives no finite cap")
    k = v_risk / s_aff
    cap = b_ratio * a_total / k
    return Out(
        int(cap),
        formula="S_cap = b × A ÷ k, k = min(Q_risk × P, B_aff) ÷ S_aff",
        inputs={
            "Q_riskTimesP": int(value_at_risk),
            "V_risk": int(v_risk),
            "k": float(k),
            "b": str(b_ratio),
            "A": a_total,
            "B_aff": b_aff,
            "S_aff": s_aff,
        },
    )


def pct(wad: int) -> str:
    """1e18 = 100% → '62.5%'。"""
    s = f"{Decimal(wad * 100) / Decimal(WAD):.4f}".rstrip("0").rstrip(".")
    return f"{s}%"


def pct_frac(x: Fraction) -> str:
    s = f"{float(x * 100):.4f}".rstrip("0").rstrip(".")
    return f"{s}%"
