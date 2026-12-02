#!/usr/bin/env python3
"""把 web/reports/ 的體檢報告寫進「本機 anvil 鏈」上的 ShortweightRegistry，並匯出 web/registry.json 給網頁的 Registry 分頁。

- 只用本機 anvil（chain 31337）與 anvil 預設、已解鎖的測試帳號（--unlocked），不讀、不用任何私鑰。
- 不部署到任何測試網或主網；要上測試網由本人決定部署鏈之後再做。

用法：python -I tools/record_local.py [--port 8550]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_AGE = 7 * 24 * 3600
UNKNOWN = str(2**256 - 1)
SIG = "recordCheck(address,(uint256,uint256,uint32,uint8,uint256,bytes32,bytes32,uint256,uint256,string))"


def run(*args: str) -> str:
    p = subprocess.run(list(args), capture_output=True, text=True, timeout=180, cwd=ROOT)
    if p.returncode != 0:
        raise RuntimeError(f"{args[0]} {args[1]} failed: {p.stderr.strip()[-400:]}")
    return p.stdout.strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8550)
    a = ap.parse_args()
    rpc = f"http://127.0.0.1:{a.port}"
    anvil = subprocess.Popen(["anvil", "--port", str(a.port), "--chain-id", "31337", "--silent"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                run("cast", "chain-id", "--rpc-url", rpc)
                break
            except Exception:
                time.sleep(0.5)
        acct = json.loads(run("cast", "rpc", "eth_accounts", "--rpc-url", rpc))[0]
        out = run("forge", "create", "src/ShortweightRegistry.sol:ShortweightRegistry", "--rpc-url", rpc,
                  "--unlocked", "--from", acct, "--broadcast", "--json", "--constructor-args", acct)
        dep = json.loads(out[out.index("{"):out.rindex("}") + 1])
        reg = dep["deployedTo"]
        run("cast", "send", reg, "setChecker(address,bool)", acct, "true", "--unlocked", "--from", acct, "--rpc-url", rpc)

        idx = json.loads((ROOT / "web/reports/index.json").read_text(encoding="utf-8"))
        rows = []
        for r in sorted(idx["reports"], key=lambda r: r["forkBlock"]):
            path = ROOT / "web/reports" / r["file"]
            rep = json.loads(path.read_text(encoding="utf-8"))
            cap = UNKNOWN if rep["supplyCapUsdg"] is None else str(round(rep["supplyCapUsdg"] * 10**6))
            lltv = UNKNOWN if rep["maxLtvPct"] is None else str(round(rep["maxLtvPct"] * 10**16))
            tup = "({},{},{},{},{},{},{},{},{},\"reports/{}\")".format(
                rep["chainId"], rep["forkBlock"], rep["assumptionsVersion"], rep["assumptionsTotal"],
                rep["statusesPacked"], rep["roleHoldersHash"], rep["reportHash"], cap, lltv, r["file"])
            tx = json.loads(run("cast", "send", reg, SIG, rep["token"], tup, "--unlocked", "--from", acct,
                                "--rpc-url", rpc, "--json"))
            violated = int(run("cast", "call", reg, "latestCheck(address)((uint256,uint256,uint32,uint8,uint8,uint256,bytes32,bytes32,uint256,uint256,uint64,address,string))",
                               rep["token"], "--rpc-url", rpc).split(",")[4].strip())
            fresh = run("cast", "call", reg, "isFresh(address,uint256)(bool)", rep["token"], str(MAX_AGE), "--rpc-url", rpc)
            rep["registryTx"] = {"network": "local anvil (chain 31337)", "registry": reg, "txHash": tx["transactionHash"],
                                 "block": int(tx["blockNumber"], 16)}
            path.write_text(json.dumps(rep, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            rows.append({
                "recordedAtUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "token": rep["token"], "tokenSymbol": rep["tokenSymbol"], "forkBlock": rep["forkBlock"],
                "violated": violated, "assumptionsTotal": rep["assumptionsTotal"],
                "positionsStuck": rep["positionsStuck"], "positionsTotal": rep["positionsTotal"],
                "supplyCapUsdg": rep["supplyCapUsdg"], "maxLtvPct": rep["maxLtvPct"],
                "reportHash": rep["reportHash"], "roleHoldersHash": rep["roleHoldersHash"],
                "txHash": tx["transactionHash"], "isFresh": fresh == "true", "report": r["file"],
            })
        registry = {
            "network": "local anvil (chain 31337) - not a public testnet",
            "registry": reg, "deployTx": dep.get("transactionHash"), "maxAgeSeconds": MAX_AGE,
            "note": "Recorded with an anvil default test account. A public testnet deployment waits for the owner's chain decision.",
            "checks": rows,
        }
        (ROOT / "web/registry.json").write_text(json.dumps(registry, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"registry {reg}: {len(rows)} checks recorded on local anvil")
    finally:
        anvil.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
