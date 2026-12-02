#!/usr/bin/env python3
"""產生一檔代幣的體檢設定檔 config/<SYMBOL>.json（唯讀；不送任何交易）。

做三件事：
1. Morpho 官方 GraphQL API：這檔代幣當擔保品的市場、有擔保品的部位（market id＋借款人地址）。
2. 公開節點唯讀 eth_getLogs：代幣權限註冊合約的 RoleGranted／RoleRevoked，算出「現在」每個角色的持有者。
3. 讀 beacon／EIP-1967 找實作合約（掃函式選擇器用）。

用法：python -I tools/make_config.py <代幣地址> <代號> [--rpc URL]
只用標準函式庫＋本機 foundry 的 cast；所有網路請求都有 timeout，不帶任何個資。
"""
import argparse
import json
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RPC = "https://rpc.mainnet.chain.robinhood.com"  # Robinhood Chain 公開節點（chain ID 4663）
API = "https://api.morpho.org/graphql"
MORPHO = "0x9D53d5E3bd5E8d4Cbfa6DB1ca238AEA02E651010"  # Morpho Blue（鏈上事實清單 C-18）
# 本機分叉裡替借款人還款用的 USDG 大戶（2026-11-11 研究時找到；只在本機分叉冒充，餘額不足時測試會改用 deal）
USDG_WHALE = "0xf70da97812cb96acdf810712aa562db8dfa3dbef"
ROLE_NAMES = [
    "DEFAULT_ADMIN_ROLE", "BURNER_ROLE", "ADMIN_BURNER_ROLE", "PAUSER_ROLE", "UNPAUSER_ROLE", "MINTER_ROLE",
    "MULTIPLIER_UPDATER_ROLE", "ORACLE_PAUSER_ROLE", "UPGRADER_ROLE", "FREEZER_ROLE", "BLACKLISTER_ROLE",
]
LOG_CHUNK = 10_000_000


def cast(*args: str) -> str:
    """呼叫本機 cast；失敗丟例外。"""
    p = subprocess.run(["cast", *args], capture_output=True, text=True, timeout=90)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip()[-300:])
    return p.stdout.strip()


def try_call(to: str, sig: str, rpc: str) -> str | None:
    try:
        return cast("call", to, sig, "--rpc-url", rpc).split()[0]
    except Exception:
        return None


def graphql(query: str) -> dict:
    req = urllib.request.Request(API, data=json.dumps({"query": query}).encode(), headers={
        "content-type": "application/json", "user-agent": "shortweight-config/0.1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.load(r)
    if "errors" in body:
        raise RuntimeError(body["errors"])
    return body["data"]


def rpc_call(method: str, params: list, rpc: str):
    wait = 2
    for _ in range(8):
        req = urllib.request.Request(rpc, data=json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(),
            headers={"content-type": "application/json", "user-agent": "shortweight-config/0.1"})
        with urllib.request.urlopen(req, timeout=40) as r:
            body = json.load(r)
        if "error" in body and body["error"].get("code") == 429:
            time.sleep(wait)
            wait *= 2
            continue
        if "error" in body:
            raise RuntimeError(body["error"])
        return body["result"]
    raise RuntimeError("rate limited")


def logs_adaptive(address: str, topic: str, start: int, end: int, rpc: str) -> list:
    """讀事件；節點逾時就把區間切半重試（Morpho 事件多，大區間會逾時）。"""
    try:
        return rpc_call("eth_getLogs", [{"address": address, "fromBlock": hex(start), "toBlock": hex(end),
                                         "topics": [topic]}], rpc)
    except (TimeoutError, OSError, RuntimeError):
        if end - start < 50_000:
            raise
        mid = (start + end) // 2
        return logs_adaptive(address, topic, start, mid, rpc) + logs_adaptive(address, topic, mid + 1, end, rpc)


def role_holders(registry: str, head: int, rpc: str) -> dict[str, list[str]]:
    """依事件順序套用 RoleGranted／RoleRevoked，回傳 {角色雜湊: [目前持有者]}。"""
    granted = cast("keccak", "RoleGranted(bytes32,address,address)")
    revoked = cast("keccak", "RoleRevoked(bytes32,address,address)")
    events = []
    for start in range(0, head + 1, LOG_CHUNK):
        end = min(start + LOG_CHUNK - 1, head)
        for topic in (granted, revoked):  # 一次只給一個 topic，公開節點才允許大範圍查詢
            events += rpc_call("eth_getLogs", [{"address": registry, "fromBlock": hex(start), "toBlock": hex(end),
                                                "topics": [topic]}], rpc)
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
    token = cast("to-check-sum-address", a.token)

    # 1. Morpho API：市場與部位
    mk = graphql('{ markets(first: 200, where: {chainId_in: [4663], collateralAssetAddress_in: ["%s"]}) '
                 '{ items { marketId lltv loanAsset { address symbol } } } }' % token)["markets"]["items"]
    ids = [m["marketId"] for m in mk]
    positions = []
    if ids:
        skip = 0
        while True:
            items = graphql('{ marketPositions(first: 1000, skip: %d, where: {chainId_in: [4663], marketUniqueKey_in: %s, '
                            'collateral_gte: "1"}) { items { market { marketId } user { address } } } }'
                            % (skip, json.dumps(ids)))["marketPositions"]["items"]
            positions += items
            if len(items) < 1000:
                break
            skip += 1000
    loan_tokens = sorted({m["loanAsset"]["address"] for m in mk})

    # 2. 權限
    head = int(rpc_call("eth_blockNumber", [], a.rpc), 16)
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

    # 3. 實作合約：beacon.implementation() → EIP-1967 實作槽 → 代幣本身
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

    # 4. Morpho 已啟用的 LLTV：讀 EnableLltv(uint256) 事件列舉候選值（分叉上再用 isLltvEnabled 逐值確認）
    topic = cast("keccak", "EnableLltv(uint256)")
    lltvs = {int(e["data"], 16) for e in logs_adaptive(MORPHO, topic, 0, head, a.rpc)}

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
        "positionMarkets": [p["market"]["marketId"] for p in positions],
        "positionUsers": [cast("to-check-sum-address", p["user"]["address"]) for p in positions],
        "loanTokens": loan_tokens,
        "lltvCandidates": [str(x) for x in sorted(lltvs)],
        "usdgWhale": cast("to-check-sum-address", USDG_WHALE),
        "queriedAtUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "queriedAtBlock": head,
        "sources": {
            "markets": "Morpho GraphQL API markets(chainId 4663, collateralAssetAddress)",
            "positions": "Morpho GraphQL API marketPositions(collateral >= 1)",
            "lltv": "eth_getLogs EnableLltv(uint256) on Morpho Blue, blocks 0..queriedAtBlock",
            "roles": "eth_getLogs RoleGranted/RoleRevoked on the token's ACCESS_CONTROLLED_REGISTRY, blocks 0..queriedAtBlock",
        },
    }
    out = Path(a.out or f"config/{a.symbol}.json")
    out.write_text(json.dumps(cfg, indent=1) + "\n", encoding="utf-8")
    print(f"{out}: markets {len(ids)}, positions {len(positions)}, privileged {len(priv)}, impl {impl}, block {head}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
