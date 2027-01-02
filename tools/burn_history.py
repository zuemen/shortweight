#!/usr/bin/env python3
"""Has the power to burn someone else's tokens been used? Read every burn of the stock tokens that are Morpho collateral.

Reads public events only and sends no transaction. About 50 minutes on the public node.

- Burns: Transfer events to the zero address, for every token that shares NVDA's role registry, from block 0.
- Mints: Transfer events from the zero address. Minted minus burned must equal totalSupply; if it does not, tokens
  moved without an event and the list of burns is not complete.
- List changes: how many market openings a rule "stop only when the role list changed since your last market" would
  have stopped.

Usage: python -I tools/burn_history.py [--to-block N] [--out web/burn-history.json]
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RPC = "https://rpc.mainnet.chain.robinhood.com"
MORPHO = "0x9d53d5e3bd5e8d4cbfa6db1ca238aea02e651010"
NVDA = "0xd0601ce157db5bdc3162bbac2a2c8af5320d9eec"
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
ZERO = "0x" + "0" * 64
SPAN = 5_000_000


class Refused(Exception):
    """The node answered with an error, for example because a range holds too many events."""


def ask(method: str, params: list):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    for pause in (1, 2, 4, 8, 16, 30, 0):
        req = urllib.request.Request(RPC, body, {"content-type": "application/json", "user-agent": "shortweight/1"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                got = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise
        except (urllib.error.URLError, TimeoutError):
            pass
        else:
            if "error" in got:
                raise Refused(str(got["error"])[:300])
            return got["result"]
        time.sleep(pause)
    raise RuntimeError("the node did not answer")


def keccak(text: str) -> str:
    return ask("web3_sha3", ["0x" + text.encode().hex()])


def call(to: str, signature: str, block: str = "latest") -> str:
    try:
        return ask("eth_call", [{"to": to, "data": keccak(signature)[:10]}, block]) or "0x"
    except Refused:
        return "0x"


def logs(address, topics: list, low: int, high: int):
    """Yield events; halve the range whenever the node refuses it."""
    try:
        yield from ask("eth_getLogs", [{"address": address, "topics": topics, "fromBlock": hex(low), "toBlock": hex(high)}])
    except Refused:
        if low >= high:
            raise
        mid = (low + high) // 2
        yield from logs(address, topics, low, mid)
        yield from logs(address, topics, mid + 1, high)


def history(address, topics: list, head: int):
    for low in range(0, head + 1, SPAN):
        yield from logs(address, topics, low, min(low + SPAN - 1, head))


def second_looks(openings: dict[str, list[int]], changes: list[int]) -> int:
    """Openings by a sender who opened a market before, with a list change in between."""
    return sum(any(a < c <= b for c in changes) for blocks in openings.values() for a, b in zip(sorted(blocks), sorted(blocks)[1:]))


def balance(minted: dict[str, int], burned: dict[str, int], supply: dict[str, int]) -> list[str]:
    """Tokens whose supply the events do not explain, to the last unit."""
    return [t for t in supply if minted.get(t, 0) - burned.get(t, 0) != supply[t]]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--to-block", type=int)
    p.add_argument("--out", default=str(ROOT / "web" / "burn-history.json"))
    a = p.parse_args()
    latest = int(ask("eth_blockNumber", []), 16)
    head = a.to_block or latest - 30
    registry = "0x" + call(NVDA, "ACCESS_CONTROLLED_REGISTRY()")[26:66]

    markets = defaultdict(list)
    for e in history(MORPHO, [keccak("CreateMarket(bytes32,(address,address,address,address,uint256))")], head):
        markets["0x" + e["data"][2:][64:128][-40:]].append((int(e["blockNumber"], 16), e["transactionHash"]))
    tokens = [t for t in markets if call(t, "ACCESS_CONTROLLED_REGISTRY()")[26:66] == registry[2:]]
    # Read the supply at the same block as the last event. The node drops old state after about 11 minutes, so this comes first.
    supply = {t: int(call(t, "totalSupply()", hex(head)), 16) for t in tokens}
    multiplier = {t: int(call(t, "uiMultiplier()"), 16) for t in tokens}

    burned, holders, count, sample = Counter(), Counter(), 0, {}
    for e in history(tokens, [TRANSFER, None, ZERO], head):
        who = "0x" + e["topics"][1][-40:]
        burned[e["address"].lower()] += int(e["data"], 16)
        holders[who] += 1
        count += 1
        sample.setdefault(who, e["transactionHash"])
    minted, mints = Counter(), 0
    for e in history(tokens, [TRANSFER, ZERO], head):
        minted[e["address"].lower()] += int(e["data"], 16)
        mints += 1

    roles = {r: sorted({int(e["blockNumber"], 16) for k in ("RoleGranted", "RoleRevoked")
                        for e in history(registry, [keccak(k + "(bytes32,address,address)"), keccak(r)], head)}) for r in ("BURNER_ROLE",)}
    openings = defaultdict(list)
    for t in tokens:
        for block, tx in markets[t]:
            openings[ask("eth_getTransactionByHash", [tx])["from"]].append(block)
    repeat = sum(len(v) - 1 for v in openings.values())

    out = {
        "what": "Every burn of the stock tokens that share NVDA's role registry and are collateral in a Morpho market",
        "chainId": 4663, "registry": registry, "fromBlock": 0, "toBlock": head,
        "toTime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(ask("eth_getBlockByNumber", [hex(head), False])["timestamp"], 16))),
        "tokens": len(tokens), "burns": count, "mints": mints,
        "burnedFrom": [{"address": w, "burns": n, "hasCode": ask("eth_getCode", [w, "latest"]) not in ("0x", ""), "example": sample[w]} for w, n in holders.most_common(50)],
        "distinctAddressesBurnedFrom": len(holders),
        "burnedFromMorpho": holders.get(MORPHO, 0),
        "supplyNotExplainedByEvents": balance(minted, burned, supply),
        "multiplier": {"belowOne": sum(v < 10**18 for v in multiplier.values()), "one": sum(v == 10**18 for v in multiplier.values()), "aboveOne": sum(v > 10**18 for v in multiplier.values())},
        "marketOpenings": {"all": sum(len(v) for v in openings.values()), "senders": len(openings), "bySenderWhoOpenedBefore": repeat,
                           "afterABurnerListChange": second_looks(openings, roles["BURNER_ROLE"])},
    }
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
