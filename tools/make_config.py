#!/usr/bin/env python3
"""Write a token's check config, config/<SYMBOL>.json (read-only; sends no transactions).

Everything is read from the chain; no indexer or API is used. It does four things:
1. CreateMarket and SupplyCollateral events on Morpho Blue: markets that take this token as collateral, markets that lend it,
   and every position that still holds collateral (market id + borrower, re-read with position() at the head block).
2. RoleGranted/RoleRevoked events on the token's access registry, to get each role's current holders.
3. Beacon / EIP-1967 slots to find the implementation contract (used to scan function selectors).
4. EnableLltv events on Morpho Blue to list candidate LLTVs (confirmed on the fork with isLltvEnabled).

Usage: python -I tools/make_config.py <token address> <SYMBOL> [--rpc URL]
SYMBOL must match ^[A-Za-z0-9._-]{1,16}$; it is checked before any network call.
Standard library plus the local foundry `cast` only; every network request has a timeout and carries no personal data.
"""
import argparse
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RPC = "https://rpc.mainnet.chain.robinhood.com"  # Robinhood Chain public node (chain ID 4663)
MORPHO = "0x9D53d5E3bd5E8d4Cbfa6DB1ca238AEA02E651010"  # Morpho Blue (on-chain fact list C-18)
# Large USDG holder used to repay borrowers on the local fork (found during research on 2026-11-11; only impersonated
# on the local fork; the test falls back to deal() if its balance is too low)
USDG_WHALE = "0xf70da97812cb96acdf810712aa562db8dfa3dbef"
ROLE_NAMES = [
    "DEFAULT_ADMIN_ROLE", "BURNER_ROLE", "ADMIN_BURNER_ROLE", "PAUSER_ROLE", "UNPAUSER_ROLE", "MINTER_ROLE",
    "MULTIPLIER_UPDATER_ROLE", "ORACLE_PAUSER_ROLE", "UPGRADER_ROLE", "FREEZER_ROLE", "BLACKLISTER_ROLE",
]
CREATE_MARKET = "CreateMarket(bytes32,(address,address,address,address,uint256))"
SUPPLY_COLLATERAL = "SupplyCollateral(bytes32,address,address,uint256)"
LOG_CHUNK = 10_000_000  # widest range the public node accepts, and only with one value per topic position
CALL_BATCH = 50
SYMBOL_RE = re.compile(r"^[A-Za-z0-9._-]{1,16}$")


def cast(*args: str) -> str:
    """Run the local cast; raise on failure."""
    p = subprocess.run(["cast", *args], capture_output=True, text=True, timeout=90)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip()[-300:])
    return p.stdout.strip()


def try_call(to: str, sig: str, rpc: str) -> str | None:
    try:
        return cast("call", to, sig, "--rpc-url", rpc).split()[0]
    except Exception:
        return None


def rpc_post(payload, rpc: str):
    """POST one JSON-RPC request or a batch; wait and retry when the node says 429 (as an HTTP status or an error code)."""
    wait = 1
    for _ in range(8):
        req = urllib.request.Request(rpc, data=json.dumps(payload).encode(), headers={
            "content-type": "application/json", "user-agent": "shortweight-config/0.2"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                body = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            body = None
        replies = body if isinstance(body, list) else [body]
        if body is None or any((x.get("error") or {}).get("code") == 429 for x in replies):
            time.sleep(wait)
            wait *= 2
            continue
        return body
    raise RuntimeError("rate limited")


def rpc_call(method: str, params: list, rpc: str):
    body = rpc_post({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, rpc)
    if "error" in body:
        raise RuntimeError(body["error"])
    return body["result"]


def logs_adaptive(address: str, topics: list[str], start: int, end: int, rpc: str) -> list:
    """Read logs in chunks the node accepts; if a chunk times out, split it in half and retry."""
    if end - start >= LOG_CHUNK:
        out = []
        for a in range(start, end + 1, LOG_CHUNK):
            out += logs_adaptive(address, topics, a, min(a + LOG_CHUNK - 1, end), rpc)
        return out
    try:
        return rpc_call("eth_getLogs", [{"address": address, "fromBlock": hex(start), "toBlock": hex(end),
                                         "topics": topics}], rpc)
    except (TimeoutError, OSError, RuntimeError):
        if end - start < 50_000:
            raise
        mid = (start + end) // 2
        return logs_adaptive(address, topics, start, mid, rpc) + logs_adaptive(address, topics, mid + 1, end, rpc)


def word(data: str, i: int) -> str:
    """The i-th 32-byte word of ABI-encoded data, without 0x."""
    return data[2 + 64 * i:2 + 64 * (i + 1)]


def split_markets(events: list, token: str) -> tuple[list[tuple[str, int, str]], list[str]]:
    """From CreateMarket events: markets with this token as collateral as (id, creation block, loan token),
    and the ids of the markets that lend this token. Event order is kept."""
    want = token.lower()
    collateral, lending = [], []
    for e in events:
        loan, coll = "0x" + word(e["data"], 0)[-40:], "0x" + word(e["data"], 1)[-40:]
        if coll == want:
            collateral.append((e["topics"][1], int(e["blockNumber"], 16), loan))
        if loan == want:
            lending.append(e["topics"][1])
    return collateral, lending


def open_positions(markets: list[tuple[str, int, str]], head: int, rpc: str) -> list[tuple[str, str]]:
    """Every (market id, borrower) that ever supplied collateral and still has some at the head block."""
    topic = cast("keccak", SUPPLY_COLLATERAL)
    pairs: dict[tuple[str, str], None] = {}
    for market_id, created, _ in markets:  # one market per query: the node refuses a list of ids over a wide range
        for e in logs_adaptive(MORPHO, [topic, market_id], created, head, rpc):
            pairs[(market_id, "0x" + e["topics"][3][-40:])] = None
    todo = list(pairs)
    selector = cast("sig", "position(bytes32,address)")
    held = []
    for i in range(0, len(todo), CALL_BATCH):
        part = todo[i:i + CALL_BATCH]
        replies = rpc_post([{"jsonrpc": "2.0", "id": n, "method": "eth_call", "params": [
            {"to": MORPHO, "data": selector + m[2:] + u[2:].rjust(64, "0")}, hex(head)]}
            for n, (m, u) in enumerate(part)], rpc)
        for r in replies:
            if "error" in r:
                raise RuntimeError(r["error"])
            if int(word(r["result"], 2), 16) > 0:
                held.append((i + r["id"], part[r["id"]]))
    return [pair for _, pair in sorted(held)]


def role_holders(registry: str, head: int, rpc: str) -> dict[str, list[str]]:
    """Apply RoleGranted/RoleRevoked in event order and return {role hash: [current holders]}."""
    granted = cast("keccak", "RoleGranted(bytes32,address,address)")
    revoked = cast("keccak", "RoleRevoked(bytes32,address,address)")
    # one topic per query, so the public node accepts a wide block range
    events = logs_adaptive(registry, [granted], 0, head, rpc) + logs_adaptive(registry, [revoked], 0, head, rpc)
    events.sort(key=lambda x: (int(x["blockNumber"], 16), int(x["logIndex"], 16)))
    holders: dict[str, set[str]] = {}
    for e in events:
        role, who = e["topics"][1], "0x" + e["topics"][2][-40:]
        s = holders.setdefault(role, set())
        if e["topics"][0] == granted:
            s.add(who)
        else:
            s.discard(who)
    return {r: sorted(s) for r, s in holders.items() if s}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("token")
    ap.add_argument("symbol")
    ap.add_argument("--rpc", default=RPC)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    if not SYMBOL_RE.fullmatch(a.symbol):
        ap.error(f"symbol {a.symbol!r} must match {SYMBOL_RE.pattern} (it is used as a file name)")
    token = cast("to-check-sum-address", a.token)

    # 1. Markets and positions, from Morpho's own events
    head = int(rpc_call("eth_blockNumber", [], a.rpc), 16)
    created = logs_adaptive(MORPHO, [cast("keccak", CREATE_MARKET)], 0, head, a.rpc)
    markets, lending_ids = split_markets(created, token)
    ids = [m[0] for m in markets]
    positions = open_positions(markets, head, a.rpc)
    loan_tokens = sorted({cast("to-check-sum-address", m[2]) for m in markets})

    # 2. Roles
    registry = try_call(token, "ACCESS_CONTROLLED_REGISTRY()(address)", a.rpc)
    names = {cast("keccak", n): n for n in ROLE_NAMES}
    names["0x" + "00" * 32] = "DEFAULT_ADMIN_ROLE(0x00)"
    priv, priv_roles, priv_role_hashes = [], [], []
    if registry:
        for role, who_list in role_holders(registry, head, a.rpc).items():
            for who in who_list:
                priv.append(cast("to-check-sum-address", who))
                priv_roles.append(names.get(role, role))
                priv_role_hashes.append(role)

    # 3. Implementation: beacon.implementation() -> EIP-1967 implementation slot -> the token itself
    impl = None
    beacon_slot = "0xa3f0ad74e5423aebfd80d3ef4346578335a9a72aeaee59ff6cb3582b35133d50"
    impl_slot = "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc"
    beacon = "0x" + cast("storage", token, beacon_slot, "--rpc-url", a.rpc)[-40:]
    if int(beacon, 16):
        impl = try_call(beacon, "implementation()(address)", a.rpc)
    if not impl:
        raw = "0x" + cast("storage", token, impl_slot, "--rpc-url", a.rpc)[-40:]
        impl = raw if int(raw, 16) else token
    impl = cast("to-check-sum-address", impl)

    # 4. LLTVs enabled on Morpho: list candidates from EnableLltv(uint256) events (each is confirmed on the fork with isLltvEnabled)
    topic = cast("keccak", "EnableLltv(uint256)")
    lltvs = {int(e["data"], 16) for e in logs_adaptive(MORPHO, [topic], 0, head, a.rpc)}

    cfg = {
        "symbol": a.symbol,
        "token": token,
        "chainId": 4663,
        "holder": MORPHO,
        "codeSource": impl,
        "accessRegistry": registry or "0x0000000000000000000000000000000000000000",
        "privileged": priv,
        "privilegedRoles": priv_roles,
        "privilegedRoleHashes": priv_role_hashes,
        "marketIds": ids,
        "lendingMarketIds": lending_ids,
        "positionMarkets": [m for m, _ in positions],
        "positionUsers": [cast("to-check-sum-address", u) for _, u in positions],
        "loanTokens": loan_tokens,
        "lltvCandidates": [str(x) for x in sorted(lltvs)],
        "usdgWhale": cast("to-check-sum-address", USDG_WHALE),
        "queriedAtUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "queriedAtBlock": head,
        "sources": {
            "markets": "eth_getLogs CreateMarket on Morpho Blue, blocks 0..queriedAtBlock",
            "positions": "eth_getLogs SupplyCollateral on Morpho Blue, then position() at queriedAtBlock",
            "lltv": "eth_getLogs EnableLltv(uint256) on Morpho Blue, blocks 0..queriedAtBlock",
            "roles": "eth_getLogs RoleGranted/RoleRevoked on the token's ACCESS_CONTROLLED_REGISTRY, blocks 0..queriedAtBlock",
        },
    }
    out = Path(a.out or f"config/{a.symbol}.json")
    out.write_text(json.dumps(cfg, indent=1) + "\n", encoding="utf-8")
    print(f"{out}: markets {len(ids)} (lending {len(lending_ids)}), positions {len(positions)}, privileged {len(priv)}, "
          f"impl {impl}, block {head}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
