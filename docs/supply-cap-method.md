# Supply cap and maximum LLTV

Implementation: [tools/shortweight_f3.py](../tools/shortweight_f3.py). Tests: [tools/tests/test_f3.py](../tools/tests/test_f3.py).

All amounts are integers in the token's smallest unit (18 decimals for stock tokens, 6 for USDG). Ratios use exact fractions.

## 1. Maximum LLTV for a new market

```
LLTV* = max { l in E : l <= L0 and l < 1 - x }
```

| Input | Meaning | Where it comes from |
|---|---|---|
| E | LLTVs enabled on Morpho | `isLltvEnabled(uint256)` on the fork, candidates from `EnableLltv` events |
| L0 | LLTV of the market that holds the stuck position | `idToMarketParams(bytes32).lltv` |
| x | Burn scenario, as a share of Morpho's token balance | `config/assumptions.json` |

Borrowing power is `l × C × P`, where C is collateral and P is the oracle price. After a burn of x, Morpho holds `(1 - x) × C`. Collateral value stays above borrowing power only if `l < 1 - x`. This holds for the market as a whole; the withdrawal queue in the replay does not go away with a lower LLTV, so the report shows both.

Market parameters in Morpho Blue are fixed at creation. The result therefore applies to new markets only.

If no enabled LLTV meets the condition, the output is Unknown with the reason "no enabled LLTV satisfies l < 1 − x".

## 2. Supply cap in USDG

```
V_risk = min(Q_risk × P, B_aff)     value at risk (USDG)
k      = V_risk / S_aff             value at risk per 1 USDG supplied
S_cap  = b × A / k                  suggested supply cap (USDG)
```

| Input | Meaning | Where it comes from |
|---|---|---|
| Q_risk | Collateral of the positions that cannot withdraw after the burn | Withdrawal replay on the fork |
| P | Market oracle price, USDG per token | `oracle.price()`, Morpho's 1e36 scale |
| B_aff | Total borrowed in the affected USDG markets | `market(bytes32).totalBorrowAssets` |
| S_aff | Total supplied in the same markets | `market(bytes32).totalSupplyAssets` |
| A | Lender's total assets | User input in `config/assumptions.json` |
| b | Bad debt the lender can absorb, as a share of A | `config/assumptions.json` |

Losses cannot exceed what was borrowed, hence the `min` with B_aff. The cap assumes the current mix of deposits and positions scales linearly; this is listed in the report's limitations.

`qBasis` in `config/assumptions.json` picks how `Q_risk` is measured:

| qBasis | Q_risk |
|---|---|
| `stuck_ledger` (default, used in the report) | Ledger collateral of the positions that cannot withdraw in full in the replay at x |
| `ledger_gap` | Shortfall at x: `max(0, ledger − balance after burn)`, which does not depend on the withdrawal order |

Any other value stops the report build. The report computes both and lists them under `supplyCapByBasis`; `supplyCapUsdg` uses the one named by `qBasis`.

## 3. Worked example: NVDA at block 127,835,253

Inputs: x = 5%, b = 1%, A = 10,000,000 USDG (example values in `config/assumptions.json`).

| Step | Value |
|---|---|
| Q_risk × P | 503,641.56 USDG |
| B_aff | 214,072.99 USDG |
| V_risk | 214,072.99 USDG |
| S_aff | 252,875.26 USDG |
| k | 0.8466 |
| S_cap | 1% × 10,000,000 / 0.8466 = 118,125.72 USDG |
| LLTV* | max { l in E : l <= 62.5% and l < 95% } = 62.5% |

E at this block: 0%, 38.5%, 62.5%, 77%, 86%, 91.5%, 94.5%, 96.5%, 98%.

At this block Q_risk × P is larger than B_aff, so V_risk is capped at B_aff and k = B_aff / S_aff, the utilization of the affected market. The cap is then b × A divided by market utilization. For x from 1% to 10% the stuck position is the same, so the cap does not change with x.

Comparison with the other basis (example inputs, same x, b and A; read from `supplyCapByBasis` in `web/reports/NVDA-127835253.json`):

| qBasis | Bound by | k | S_cap |
|---|---|---|---|
| `stuck_ledger` (used) | B_aff | 0.8466 | 118,125.72 USDG |
| `ledger_gap` (comparison) | Q_risk | 0.1392 | 718,402.55 USDG |

## 4. Unknown inputs

If an input cannot be read (RPC failure, missing function, oracle revert, replay not run), every output that depends on it is Unknown, with the reason shown next to it. Defaults are never filled in. LLTV* and S_cap are judged separately: a missing A makes S_cap Unknown but leaves LLTV* intact.
