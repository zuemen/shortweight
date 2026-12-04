#!/usr/bin/env python3
"""把分叉體檢的原始輸出（out-reports/<代號>-<區塊>.raw.json）變成網頁讀的報告 JSON（web/reports/）。

做的事：套 F3 算法（tools/shortweight_f3.py）、整理欄位名（照 網頁設計規範.md）、附每個數字的出處、
算報告雜湊（SHA-256，不含 reportHash 與 registryTx 兩欄），並更新 web/reports/index.json。

用法：python -I tools/build_report.py out-reports/NVDA-127835253.raw.json [--assumptions config/assumptions.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shortweight_f3 import WAD, lltv_star, pct, supply_cap  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
USDG = "0x5fc5360D0400a0Fd4f2af552ADD042D716F1d168".lower()  # 鏈上 symbol() = USDG、name() = Global Dollar
MORPHO_DOC = "https://github.com/morpho-org/morpho-blue/blob/27dce71d3654fbd9d0816b3714cec8eb26290b22/src/interfaces/IMorpho.sol#L104-L120"

ASSUMPTIONS = {
    "A1": {
        "title": "Balance only decreases on transfer",
        "quote": "The token balance of Morpho should only decrease on `transfer` and `transferFrom`. "
                 "In particular, tokens with burn functions are not supported.",
        "source": MORPHO_DOC, "sourceLabel": "Morpho Blue IMorpho.sol L108-109",
    },
    "A2": {
        "title": "Exact amount on transfer (no fee)",
        "quote": "The token balance of the sender (resp. receiver) should decrease (resp. increase) by exactly the "
                 "given amount on `transfer` and `transferFrom`. In particular, tokens with fees on transfer are not supported.",
        "source": MORPHO_DOC, "sourceLabel": "Morpho Blue IMorpho.sol L111-112",
    },
    "A3": {
        "title": "No re-entry on transfer",
        "quote": "The token should not re-enter Morpho on `transfer` nor `transferFrom`.",
        "source": MORPHO_DOC, "sourceLabel": "Morpho Blue IMorpho.sol L110",
    },
    "A4": {
        "title": "Issuer can pause or freeze",
        "quote": "The token should not revert on `transfer` and `transferFrom` if balances and approvals are right. "
                 "(liveness assumption: if broken, funds could get stuck)",
        "source": MORPHO_DOC, "sourceLabel": "Morpho Blue IMorpho.sol L117-120",
    },
    "A5": {
        "title": "Shares per token can go down (multiplier)",
        "quote": "make a downward adjustment to the Products if such pre-funding exceeds the net amount received",
        "source": "https://cdn.robinhood.com/assets/robinhood/legal/rhj_base_prospectus_supplement_09_november_2026.pdf",
        "sourceLabel": "Robinhood Base Prospectus supplement, 2026-11-09, p.1 (not a Morpho assumption)",
    },
    "A6": {
        "title": "Oracle pause flag is advisory",
        "quote": "The flag is advisory and not enforced on-chain",
        "source": "https://docs.robinhood.com/chain/oracles-and-price-feeds",
        "sourceLabel": "Robinhood Chain docs, oracles and price feeds (not a Morpho assumption)",
    },
}

LIMITATIONS = [
    "Local fork simulation: the burn is executed on an in-memory fork by impersonating a role holder; no mainnet transaction was sent.",
    "Capability, not prediction: the issuer's terms allow reducing holdings, but this report does not claim it will happen.",
    "Burn-style functions are probed by known names (burn, adminBurn, burnFrom) and a 30-day time jump; a function with another name could be missed.",
    "Positions come from the Morpho API list and are re-read on-chain at the fork block; positions missing from the API list are not replayed.",
    "Supply cap assumes the current deposit and position mix scales linearly (F3 2.1).",
    "Assumption values x, b and A are demo values until the owner sets them.",
    "Upgradeable tokens (proxy or beacon) can change code later; this check covers the code at the fork block only.",
    "Prices use the market oracle in USDG; 1 USDG is treated as 1 USD for the USD figure.",
]


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def report_hash(rep: dict) -> str:
    body = {k: v for k, v in rep.items() if k not in ("reportHash", "registryTx")}
    return "0x" + hashlib.sha256(canonical(body)).hexdigest()


def tokens(raw: int, decimals: int = 18) -> float:
    return raw / 10**decimals


def build(raw: dict, asm: dict, cfg: dict) -> dict:
    x = Fraction(asm["x"])
    b = Fraction(asm["b"])
    a_total = int(Fraction(asm["aUsdg"]) * 10**6)
    block = raw["forkBlock"]
    ts = datetime.fromtimestamp(raw["forkTimestamp"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    src_fork = f"fork block {block}"

    results = []
    for r in raw["results"]:
        meta = ASSUMPTIONS[r["id"]]
        results.append({**r, **meta})
    violated = sum(1 for r in results if r["status"] == "FAIL")

    replays = raw.get("replays", [])
    x_bps = int(x * 10_000)
    main = next((rp for rp in replays if rp["burnBps"] == x_bps), None)

    # F3：LLTV*
    f3 = raw.get("f3", {})
    enabled = [int(v) for v in f3.get("lltvEnabled", [])] or None
    usdg_markets = [m for m in f3.get("markets", []) if m["loanToken"].lower() == USDG]
    other_markets = [m for m in f3.get("markets", []) if m["loanToken"].lower() != USDG]
    l0 = price = None
    checked_market = None
    if main and main["positionsStuck"] > 0:
        largest = main["largestStuckMarket"].lower()
        checked_market = next((m for m in usdg_markets if m["id"].lower() == largest), None) or (
            usdg_markets[0] if usdg_markets else None)
    if checked_market:
        l0 = int(checked_market["lltv"])
        price = int(checked_market["oraclePrice"]) if checked_market["oraclePrice"] else None
    lt = lltv_star(enabled, l0, x)
    if l0 is None and lt.value is None:
        lt.reason = ("no balance-reducing function found, so the burn scenario does not apply"
                     if not main else "no stuck position in a USDG market at this scenario")

    # F3：supply cap
    q_risk = int(main["stuckAmount"]) if main else None
    b_aff = sum(int(m["totalBorrowAssets"]) for m in usdg_markets) if usdg_markets else None
    s_aff = sum(int(m["totalSupplyAssets"]) for m in usdg_markets) if usdg_markets else None
    cap = supply_cap(q_risk, price, b_aff, s_aff, a_total, b)
    if main is None:
        cap.reason = "no balance-reducing function found, so the burn scenario does not apply"

    holder_bal = int(raw["holderBalance"])
    collateral_usd = None
    if price:
        collateral_usd = round(holder_bal * price / 10**36 / 10**6, 2)

    def rp_out(rp: dict) -> dict:
        return {
            "burnPct": rp["burnBps"] / 100,
            "positionsTotal": rp["positionsTotal"],
            "positionsStuck": rp["positionsStuck"],
            "stuckAmount": round(tokens(int(rp["stuckAmount"])), 6),
            "ledger": round(tokens(int(rp["ledger"])), 6),
            "balanceBefore": round(tokens(int(rp["balanceBefore"])), 6),
            "burned": round(tokens(int(rp["burned"])), 6),
            "balanceAfterBurn": round(tokens(int(rp["balanceAfterBurn"])), 6),
            "balanceLeft": round(tokens(int(rp["balanceLeft"])), 6),
            "largestStuck": round(tokens(int(rp["largestStuck"])), 6),
            "positions": [
                {"collateral": round(tokens(int(p["collateral"])), 6), "borrowed": p["borrowed"], "withdrawn": p["withdrawn"]}
                for p in rp["positions"]
            ],
        }

    burners = sorted({r["holder"] for r in raw.get("roles", []) if r["role"] == "BURNER_ROLE" and r["hasRoleNow"]})
    rep = {
        "schema": "shortweight-report/1",
        "reportId": f"SW-{raw['symbol']}-{block}",
        "chainId": raw["chainId"],
        "forkBlock": block,
        "forkTimestampUtc": ts,
        "token": raw["token"],
        "tokenSymbol": raw["symbol"],
        "holder": raw["holder"],
        "holderLabel": "Morpho Blue",
        "holderBalance": round(tokens(holder_bal), 6),
        "assumptionsVersion": 1,
        "assumptionsTotal": len(results),
        "violated": violated,
        "results": results,
        "statusesPacked": raw["statusesPacked"],
        "burner": raw["burner"],
        "burnerRoleHolders": len(burners),
        "roleHoldersHash": raw["roleHoldersHash"],
        "roles": raw.get("roles", []),
        "burnPct": float(x * 100) if main else None,
        "positionsTotal": main["positionsTotal"] if main else raw.get("positionsWithCollateral"),
        "positionsStuck": main["positionsStuck"] if main else 0,
        "stuckAmount": round(tokens(int(main["stuckAmount"])), 6) if main else 0,
        "replay": rp_out(main) if main else None,
        "replays": [rp_out(rp) for rp in replays],
        "collateralUsd": collateral_usd,
        "supplyCapUsdg": round(cap.value / 10**6, 2) if cap.value is not None else None,
        "supplyCapReason": cap.reason,
        "supplyCapFormula": cap.formula,
        "supplyCapInputs": {k: (str(v) if isinstance(v, int) else v) for k, v in cap.inputs.items()},
        "maxLtvPct": float(Fraction(lt.value * 100, WAD)) if lt.value is not None else None,
        "maxLtvReason": lt.reason,
        "maxLtvFormula": lt.formula,
        "currentLltvPct": float(Fraction(l0 * 100, WAD)) if l0 is not None else None,
        "lltvEnabledPct": [pct(v) for v in (enabled or [])],
        "checkedMarket": checked_market["id"] if checked_market else None,
        "affectedMarketsUsdg": [m["id"] for m in usdg_markets],
        "affectedMarketsOtherLoan": [m["id"] for m in other_markets],
        "assumptionValues": asm,
        "guardDemo": raw.get("guardDemo"),
        "limitations": LIMITATIONS,
        "sources": [
            {"field": "results, replays, holderBalance, roles", "source": f"local fork of Robinhood Chain (4663), {src_fork}", "date": ts},
            {"field": "positions list", "source": cfg.get("sources", {}).get("positions", ""), "date": cfg.get("queriedAtUtc")},
            {"field": "role holders", "source": cfg.get("sources", {}).get("roles", ""), "date": cfg.get("queriedAtUtc")},
            {"field": "lltvEnabledPct", "source": "Morpho isLltvEnabled() on the fork; candidates from EnableLltv events", "date": ts},
            {"field": "collateralUsd, supplyCapUsdg", "source": "market oracle price() and market() totals on the fork", "date": ts},
            {"field": "x, b, A", "source": "config/assumptions.json (demo values)", "date": None},
        ],
        "reportHash": None,
        "registryTx": None,
    }
    rep["reportHash"] = report_hash(rep)
    return rep


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("raw")
    ap.add_argument("--assumptions", default=str(ROOT / "config" / "assumptions.json"))
    ap.add_argument("--outdir", default=str(ROOT / "web" / "reports"))
    a = ap.parse_args()
    raw = json.loads(Path(a.raw).read_text(encoding="utf-8"))
    asm = json.loads(Path(a.assumptions).read_text(encoding="utf-8"))
    cfg_path = ROOT / "config" / f"{raw['symbol']}.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    rep = build(raw, asm, cfg)
    Path(a.outdir).mkdir(parents=True, exist_ok=True)  # 輸出資料夾不存在時自己建（例如 $TEMP/swrep）
    out = Path(a.outdir) / f"{raw['symbol']}-{raw['forkBlock']}.json"
    out.write_text(json.dumps(rep, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    idx_path = Path(a.outdir) / "index.json"
    idx = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.exists() else {"reports": []}
    idx["reports"] = [r for r in idx["reports"] if r["file"] != out.name] + [{
        "file": out.name, "token": rep["token"], "tokenSymbol": rep["tokenSymbol"], "forkBlock": rep["forkBlock"],
        "forkTimestampUtc": rep["forkTimestampUtc"], "violated": rep["violated"], "reportHash": rep["reportHash"],
    }]
    idx["reports"].sort(key=lambda r: (r["tokenSymbol"], r["forkBlock"]))
    idx_path.write_text(json.dumps(idx, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{out}: violated {rep['violated']}/{rep['assumptionsTotal']}, stuck {rep['positionsStuck']}/{rep['positionsTotal']}, "
          f"cap {rep['supplyCapUsdg']} USDG, maxLTV {rep['maxLtvPct']}%, hash {rep['reportHash']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
