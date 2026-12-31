#!/usr/bin/env python3
"""Turn a fork check's raw output (out-reports/<SYMBOL>-<block>.raw.json) into the report JSON the page reads (web/reports/).

It applies the F3 formulas (tools/shortweight_f3.py), names the fields for the page, attaches a source to each number,
computes the report hash (SHA-256 over everything except reportHash and registryTx) and updates web/reports/index.json.

Exit code 2, with nothing written, when an input file cannot be parsed or when the burn scenario x in the
assumptions file was not replayed on the fork.

Usage: python -I tools/build_report.py out-reports/NVDA-127835253.raw.json [--assumptions config/assumptions.json] [--outdir DIR]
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
from shortweight_f3 import ORACLE_PRICE_SCALE, WAD, Out, lltv_star, pct, supply_cap  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
USDG = "0x5fc5360D0400a0Fd4f2af552ADD042D716F1d168".lower()  # on-chain symbol() = USDG, name() = Global Dollar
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
        "quote": "The token should not revert on `transfer` and `transferFrom` if balances and approvals are right.",
        "quoteNote": "IMorpho.sol lists this under the liveness assumptions: if it breaks, funds can get stuck.",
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
    "Burn-style functions are probed by known names (burn, adminBurn, burnFrom) and a 30-day time jump; a function with another name could be missed.",
    "Positions come from Morpho's SupplyCollateral events and are re-read on-chain at the fork block; positions opened between the event query and the fork block are not replayed.",
    "The replay withdraws collateral positions only. People who supplied the token to lend are owed from the same balance: they count in the shortfall, not in the positions.",
    "Supply cap assumes the current deposit and position mix scales linearly (docs/supply-cap-method.md).",
    "x, b and A are inputs; change them in config/assumptions.json.",
    "Upgradeable tokens (proxy or beacon) can change code later; this check covers the code at the fork block only.",
    "Prices use the market oracle in USDG; 1 USDG is treated as 1 USD for the USD figure.",
    "Withdrawals are replayed smallest position first; a different order changes which positions are stuck, not the shortfall.",
]
# Added to a report whose raw file was written before the fork check read the lending side (2026-12-31)
NO_LENDING_SIDE = ("This fork run did not read tokens supplied to lend, so the shortfall is a lower bound.")

Q_BASES = ("stuck_ledger", "ledger_gap")
NO_BURN = "no balance-reducing function found, so the burn scenario does not apply"


class ReportError(Exception):
    """An input problem that stops the build; main() prints it and exits with code 2."""


def bps_label(bps: int | Fraction) -> str:
    """Basis points as a percent label: 10 -> '0.1', 500 -> '5'."""
    return f"{float(Fraction(bps) / 100):.4f}".rstrip("0").rstrip(".")


def shortfall_raw(rp: dict, lending: int = 0) -> int:
    """Tokens Morpho owes but no longer holds after the burn, smallest unit:
    max(0, collateral ledger + supplied-to-lend and not borrowed - balanceAfterBurn).

    It does not depend on the withdrawal order."""
    return max(0, int(rp["ledger"]) + lending - int(rp["balanceAfterBurn"]))


def short_if_largest_first(rp: dict) -> int:
    """Positions that get less than they are owed when the largest withdraw first.

    Morpho pays partial withdrawals, so once the balance runs out everyone after that point is short."""
    left, short = int(rp["balanceAfterBurn"]), 0
    for c in sorted((int(p["collateral"]) for p in rp["positions"]), reverse=True):
        if c > left:
            short += 1
        left = max(0, left - c)
    return short


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def report_hash(rep: dict) -> str:
    body = {k: v for k, v in rep.items() if k not in ("reportHash", "registryTx")}
    return "0x" + hashlib.sha256(canonical(body)).hexdigest()


def tokens(raw: int, decimals: int = 18) -> float:
    return raw / 10**decimals


def build(raw: dict, asm: dict, cfg: dict) -> dict:
    try:
        x = Fraction(asm["x"])
        b = Fraction(asm["b"])
        a_total = int(Fraction(asm["aUsdg"]) * 10**6)
    except (KeyError, ValueError, TypeError, ZeroDivisionError) as e:
        raise ReportError(f"assumptions: x, b and aUsdg must be numbers in quotes ({e!r})") from e
    block = raw["forkBlock"]
    ts = datetime.fromtimestamp(raw["forkTimestamp"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    src_fork = f"fork block {block}"

    results = []
    for r in raw["results"]:
        meta = ASSUMPTIONS[r["id"]]
        results.append({**r, **meta})
    violated = sum(1 for r in results if r["status"] == "FAIL")

    replays = raw.get("replays", [])
    lending = int(raw["lendingOwed"]) if "lendingOwed" in raw else None
    main = None
    if replays:
        x_bps = x * 10_000
        main = next((rp for rp in replays if rp["burnBps"] == x_bps), None)
        if main is None:
            avail = ", ".join(bps_label(rp["burnBps"]) for rp in sorted(replays, key=lambda r: r["burnBps"]))
            hint = (f"Re-run the fork check with SW_BURN_BPS={int(x_bps)}." if x_bps.denominator == 1 and 0 < x_bps < 10_000
                    else "x must be a whole number of basis points between 0.01% and 99.99%.")
            raise ReportError(f"x = {bps_label(x_bps)}% was not replayed (available: {avail}). {hint}")

    # F3: LLTV*
    f3 = raw.get("f3", {})
    enabled = [int(v) for v in f3.get("lltvEnabled", [])] or None
    usdg_markets = [m for m in f3.get("markets", []) if m["loanToken"].lower() == USDG]
    other_markets = [m for m in f3.get("markets", []) if m["loanToken"].lower() != USDG]
    l0 = price = None
    checked_market = None
    market_note = None  # set when the stuck positions cannot be priced against a single USDG market
    if main and main["positionsStuck"] > 0:
        largest = main["largestStuckMarket"].lower()
        checked_market = next((m for m in usdg_markets if m["id"].lower() == largest), None)
        if checked_market is None:
            where = ("lends a token other than USDG" if any(m["id"].lower() == largest for m in other_markets)
                     else "is not in the fork's market list")
            market_note = (f"the largest stuck position is in market {largest}, which {where}; "
                           "the USDG-based LLTV and supply cap are not computed")
    if checked_market:
        l0 = int(checked_market["lltv"])
        price = int(checked_market["oraclePrice"]) if checked_market["oraclePrice"] else None
    lt = lltv_star(enabled, l0, x)
    if not replays:
        lt.reason = NO_BURN
    elif market_note:
        lt.reason = market_note
    elif l0 is None and lt.value is None:
        lt.reason = "no stuck position in a USDG market at this scenario"

    # F3: supply cap, once per Q_risk basis
    q_basis = asm.get("qBasis", "stuck_ledger")
    if q_basis not in Q_BASES:
        raise ReportError(f"qBasis must be one of {', '.join(Q_BASES)}; got {q_basis!r}")
    b_aff = sum(int(m["totalBorrowAssets"]) for m in usdg_markets) if usdg_markets else None
    s_aff = sum(int(m["totalSupplyAssets"]) for m in usdg_markets) if usdg_markets else None
    stuck_markets = {m.lower() for m in main.get("stuckMarkets", [])} if main else set()

    def cap_for(basis: str) -> Out:
        q_risk = None
        if main:
            q_risk = int(main["stuckAmount"]) if basis == "stuck_ledger" else shortfall_raw(main, lending or 0)
        out = supply_cap(q_risk, price, b_aff, s_aff, a_total, b)
        if not replays:
            return Out(None, reason=NO_BURN)
        if market_note:
            return Out(None, reason=market_note)
        if len(stuck_markets) > 1:
            return Out(None, reason=f"stuck positions span {len(stuck_markets)} markets; the raw file does not yet "
                                    "carry each position's market, so Q_risk cannot be split by market")
        return out

    caps = {basis: cap_for(basis) for basis in Q_BASES}
    cap = caps[q_basis]

    def usdg(raw_amount: int | None) -> float | None:
        if raw_amount is None or not price:
            return None
        return round(float(Fraction(raw_amount * price, ORACLE_PRICE_SCALE * 10**6)), 2)

    def cap_view(c: Out) -> dict:
        return {
            "supplyCapUsdg": round(c.value / 10**6, 2) if c.value is not None else None,
            "k": c.inputs.get("k"),
            "boundBy": c.inputs.get("boundBy"),
            "reason": c.reason,
            "inputs": {k: (str(v) if isinstance(v, int) else v) for k, v in c.inputs.items()},
        }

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
            "shortfall": round(tokens(shortfall_raw(rp, lending or 0)), 6),
            "shortfallUsdg": usdg(shortfall_raw(rp, lending or 0)),
            "positionsShortLargestFirst": short_if_largest_first(rp),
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
        "lendingOwed": round(tokens(lending), 6) if lending is not None else None,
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
        "shortfall": round(tokens(shortfall_raw(main, lending or 0)), 6) if main else None,
        "shortfallUsdg": usdg(shortfall_raw(main, lending or 0)) if main else None,
        "collateralUsd": collateral_usd,
        "supplyCapUsdg": round(cap.value / 10**6, 2) if cap.value is not None else None,
        "supplyCapReason": cap.reason,
        "supplyCapFormula": cap.formula,
        "supplyCapInputs": {k: (str(v) if isinstance(v, int) else v) for k, v in cap.inputs.items()},
        "supplyCapQBasis": q_basis,
        "supplyCapBoundBy": cap.inputs.get("boundBy"),
        "supplyCapByBasis": {basis: cap_view(c) for basis, c in caps.items()},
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
        "limitations": LIMITATIONS + ([NO_LENDING_SIDE] if lending is None else []),
        "sources": [
            {"field": "results, replays, holderBalance, roles", "source": f"local fork of Robinhood Chain (4663), {src_fork}", "date": ts},
            {"field": "positions list", "source": cfg.get("sources", {}).get("positions", ""), "date": cfg.get("queriedAtUtc")},
            {"field": "role holders", "source": cfg.get("sources", {}).get("roles", ""), "date": cfg.get("queriedAtUtc")},
            {"field": "lltvEnabledPct", "source": "Morpho isLltvEnabled() on the fork; candidates from EnableLltv events", "date": ts},
            {"field": "collateralUsd, supplyCapUsdg, shortfallUsdg", "source": "market oracle price() and market() totals on the fork", "date": ts},
            {"field": "x, b, A", "source": "config/assumptions.json", "date": None},
        ],
        "reportHash": None,
        "registryTx": None,
    }
    rep["reportHash"] = report_hash(rep)
    return rep


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ReportError(f"{path}: cannot read JSON ({e})") from e


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("raw")
    ap.add_argument("--assumptions", default=str(ROOT / "config" / "assumptions.json"))
    ap.add_argument("--outdir", default=str(ROOT / "web" / "reports"))
    a = ap.parse_args()
    try:
        raw = read_json(Path(a.raw))
        asm = read_json(Path(a.assumptions))
        cfg_path = ROOT / "config" / f"{raw['symbol']}.json"
        cfg = read_json(cfg_path) if cfg_path.exists() else {}
        rep = build(raw, asm, cfg)
    except ReportError as e:
        print(f"build_report: {e}", file=sys.stderr)
        return 2
    Path(a.outdir).mkdir(parents=True, exist_ok=True)  # create the output folder if missing (e.g. $TEMP/swrep)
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
