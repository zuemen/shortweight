# Sources for every figure

Run all commands from the repository root. Public node: `https://rpc.mainnet.chain.robinhood.com` (Robinhood Chain, chain ID 4663). Numbers change with the block; every figure here is pinned to the block shown.

## 0. Background facts in the README

| Figure | Value | Source |
|---|---|---|
| USR minted without authorization | 80 million = 50 million (22 March 2026, 02:21 UTC) + 30 million (03:41 UTC), each against a 100,000 USDC deposit | Deloitte Tohmatsu LLC, "Cybersecurity Issues and Countermeasures in Crypto-Asset-Related Businesses", 30 June 2026, case study (7), p. 49, which cites Resolv's own postmortem: https://www.fsa.go.jp/policy/bgin/ResearchPaper_dtc_20260630_en.pdf |
| Issuer may reduce holdings | "may include proportionately reducing the number of Products held by such Investors" | Base prospectus supplement, 9 November 2026, p. 1: https://cdn.robinhood.com/assets/robinhood/legal/rhj_base_prospectus_supplement_09_november_2026.pdf |

## 1. Why the repo ships a state cache

| Figure | Value | Measured | How to reproduce |
|---|---|---|---|
| History kept by the public node | State between 6,187 and 6,243 blocks back: 6,187 is available, 6,243 is not; about 11 minutes | 2026-12-02 02:24 UTC (head 127,821,945) | Binary search with `cast balance <Morpho> --block $((H-d))`; command A below |
| Block time | 3,600 blocks ≈ 374 seconds (≈ 0.104 s per block) | Same | Difference of `cast block <H> -f timestamp` and `<H-3600>` |
| Block 127,832,692 expired on the public node | `historical state … is not available` | 02:54 UTC | `cast call <NVDA> 'balanceOf(address)(uint256)' <Morpho> --block 127832692 --rpc-url <node>` |
| Block 127,835,253 expired on the public node | Same | Available at 02:55, gone at 02:58 UTC | Same, with that block number |
| Size of `anvil_dumpState` in fork mode | 1,261 bytes, holding only the 10 default anvil accounts; state fetched from the fork is not included | 02:46 UTC | Start `anvil --fork-url <node>`, run the fork check, then `cast rpc anvil_dumpState` and decode `accounts` |
| Size of Foundry's pinned-block state cache | NVDA block 127,835,253: 112,770 bytes; WETH block 127,838,612: 21,981 bytes (zstd) | 02:50, 02:54 UTC | `~/.foundry/cache/rpc/4663/N` after `forge test … --fork-block-number N`; copies in `snapshots/rpc-cache/4663/` |
| Re-run from the cache after the node expired | Output JSON identical field by field; 7 to 8 seconds | 127,832,692 at 02:54, 127,835,253 at 02:59 UTC | Copy the cache file to `~/.foundry/cache/rpc/4663/`, run the README fork command, compare the two raw JSON files |
| Fully offline re-run | Fails: forge still asks the node for chain ID and block header | 02:55 UTC | Same, with `--fork-url http://127.0.0.1:9` |
| First full check at the latest block | Through local anvil: 202 seconds; directly against the node: 183 seconds | 02:43, 02:47 UTC | `finished in` from `forge test` |

Command A (history depth):
```bash
R=https://rpc.mainnet.chain.robinhood.com; H=$(cast block-number --rpc-url $R); lo=3600; hi=7200
while [ $((hi-lo)) -gt 100 ]; do m=$(((lo+hi)/2)); if cast balance 0x9D53d5E3bd5E8d4Cbfa6DB1ca238AEA02E651010 --block $((H-m)) --rpc-url $R >/dev/null 2>&1; then lo=$m; else hi=$m; fi; done; echo $lo $hi
```

## 2. NVDA fork check (report `web/reports/NVDA-127835253.json`)

Fork block 127,835,253 (2026-12-02 02:47:11 UTC). To reproduce, follow the second block of "How to reproduce" in the README: load the cache, run `forge test` at the pinned block, then `build_report.py`.

| Figure | Value | Field in the raw JSON |
|---|---|---|
| NVDA held by Morpho | 5,067.010582 NVDA (raw 5067010581793661885716, rounded to 6 decimals in the report) | `holderBalance` |
| Morpho ledger total (collateral of 95 positions) | 5,038.167687 NVDA | `replays[].ledger` |
| Positions with collateral | 95 (95 from the API, 95 after re-reading on-chain and removing duplicates) | `replays[].positionsTotal` |
| Markets with NVDA as collateral | 20 | `marketIds` in `config/NVDA.json` (Morpho API, 2026-12-02 ~02:3x UTC) |
| Role holders, all roles | 17 role assignments across 15 addresses, all still true under `hasRole` on the fork; 3 addresses hold BURNER_ROLE | `roles`; events read up to block 127,830,579 |
| A1 | FAIL: `burn(address,uint256)` succeeded from 3 of the 15 role-holder addresses tried as caller (first 0x1364…9C08); `adminBurn(address,uint256)` from 1 of 15 (0x957B…74D4); an unprivileged caller failed. Each address is tried once, even if it holds several roles | `results[0]` |
| A2 | PASS: a transfer of 5.067010581793661885 NVDA moved exactly that amount for sender and receiver, for both `transfer` and `transferFrom` | `results[1]` |
| A3 | PASS: no call into the sending or receiving contract during transfer | `results[2]` |
| A4 | WARN: `paused()` reads false; after `pause()` from 0xFCcF…Ab23, a transfer from the holder reverts | `results[3]` |
| A5 | WARN: `updateMultiplier(uint256)` from 0x9290…8143 lowers `uiMultiplier()` from 1001881931119260730 to 901693738007334657 | `results[4]` |
| A6 | WARN: `oraclePaused()` reads false; `pauseOracle()` from 0x7369…4aBC sets it to true | `results[5]` |
| Burn 0.1% (5.07 NVDA) | 0 of 95 cannot withdraw | `replays[0]` |
| Burn 1% | 1 of 95 cannot withdraw, 3,212.286010 NVDA | `replays[1]` |
| Burn 5% (253.35 NVDA) | 1 of 95 cannot withdraw, 3,212.286010 NVDA; after the other 94 withdraw, Morpho holds 2,987.778375 NVDA | `replays[2]` |
| Burn 10% | 1 of 95 cannot withdraw, 3,212.286010 NVDA | `replays[3]` |
| Shortfall per scenario | 0.1%: 0 NVDA (0 USDG); 1%: 21.827211 NVDA (3,422.20 USDG); 5%: 224.507634 NVDA (35,199.66 USDG); 10%: 477.858164 NVDA (74,921.48 USDG). Shortfall = max(0, ledger − balance after burn); it does not depend on the withdrawal order | report `replays[i].shortfall`, `replays[i].shortfallUsdg`; the 5% scenario is also in top-level `shortfall`, `shortfallUsdg` |
| Stuck position as a share of Morpho's balance | 63.4% = 3,212.286010 ÷ 5,067.010582 | report `replays[1].stuckAmount` ÷ `holderBalance` |
| Ledger below balance at the fork block | 28.84 NVDA = 5,067.010582 − 5,038.167687; cause not identified | report `holderBalance` − `replays[i].ledger` |
| Enabled LLTVs | 0, 38.5%, 62.5%, 77%, 86%, 91.5%, 94.5%, 96.5%, 98% (9 from `EnableLltv` events, all true under `isLltvEnabled` on the fork) | `f3.lltvEnabled` |
| Market of the stuck position | 1 market (`0x8b16…9c3e`, lends USDG, LLTV 62.5%): supplied 252,875.256877, borrowed 214,072.994850 USDG | `f3.markets` |
| Oracle price | 156786027027203986593402197 (1e24 scale) = 156.79 USDG per NVDA | `f3.markets[0].oraclePrice` |
| Value of Morpho's NVDA | 794,436.46 USDG ≈ 794,436 USD at 1 USDG = 1 USD | report `collateralUsd` |
| Suggested supply cap | 118,125.72 USDG (x = 5%, b = 1%, A = 10,000,000 USDG) | report `supplyCapUsdg` |
| Maximum LLTV for a new market | 62.5% (L0 62.5%, x 5%) | report `maxLtvPct` |
| Guarded market creation | A new 38.5% NVDA market on the fork is blocked by GuardedMarketCreator (AssumptionsViolated). Rule: the guard blocks when the check is not fresh, any assumption FAILs, or A1, A2 or A3 is UNKNOWN; it blocks an LLTV above the suggested maximum, and does not limit LLTV when the check has no suggested maximum | `guardDemo`; [src/GuardedMarketCreator.sol](../src/GuardedMarketCreator.sol) |
| Report hash | 0x59234616e98f8b98991c3ad7890e7a7e8b7392099ec9a12494d41c3dcc0e005f (SHA-256, excluding `reportHash` and `registryTx`) | report `reportHash`; `tools/tests/test_reports.py` checks that regenerating the report gives the same hash |

Method for the supply cap and LLTV: [supply-cap-method.md](supply-cap-method.md).

## 3. WETH control (report `web/reports/WETH-127838612.json`)

| Figure | Value |
|---|---|
| A1 to A5 | All PASS; A6 UNKNOWN (no `oraclePaused` flag on the token) |
| Positions with collateral | 70 (37 markets) |
| Role holders | 0 (no `ACCESS_CONTROLLED_REGISTRY`; the token is a proxy with implementation 0xC6B8…947e, and upgrade rights are outside this check) |
| Guarded market creation | A new 38.5% market is created |
| Report hash | 0x171caffd1cd0f6462cde1686e2ba9bcee727b8f02160f052944ce2f425037b0e |

To reproduce: `cp snapshots/rpc-cache/4663/127838612 ~/.foundry/cache/rpc/4663/`, then `SW_CONFIG=config/WETH.json forge test --match-test test_fork_check --fork-url <node> --fork-block-number 127838612 -vv`.

## 4. Quality figures

| Figure | Value | How to reproduce |
|---|---|---|
| Foundry tests | 45 passed, 0 failed, 1 skipped (the fork check without `SW_CONFIG`); measured at commit 0569cc8 | `forge test` |
| Registry unit tests | 23, including 1 fuzz test with 256 runs | `forge test --match-contract ShortweightRegistryTest` |
| GuardedMarketCreator unit tests | 17 | `forge test --match-contract GuardedMarketCreatorTest` |
| Invariants | 3, each 128 runs × depth 32, 4,096 calls, 0 reverts | `forge test --match-contract Invariant` |
| Mutation testing | Standard ERC-20 passes A1 to A5 (no false positive); 8 of 8 variants caught | `forge test --match-contract MutationTest`; results in `out-reports/mutation.json` |
| Coverage of src/ | Lines 100% (97/97), statements 100% (118/118), branches 100% (22/22), functions 100% (19/19) | `forge coverage --no-match-coverage "test\|script\|lib" --ir-minimum` |
| Slither 0.11.6 | 0 high, 0 medium, 3 low; see [quality.md](quality.md) for each finding | `python -m slither . --filter-paths "lib/\|test/" --exclude-informational --exclude-optimization` |
| Python tests | 32 unittest cases: 15 for the supply-cap method (`test_f3.py`), 17 for report reproducibility (`test_reports.py`) | `python -I -m unittest discover -s tools/tests -p "test_*.py"` |
| Supply-cap worked example in the tests | 114,122.6 USDG (k = 0.87625) | `test_doc_example` |
| Page width | At 320, 375, 414 and 768 px, `scrollWidth` equals the viewport (no horizontal scroll); 0 console errors in the main flow | Playwright |
| Local registry | ShortweightRegistry on anvil (chain 31337) at `0x5FbD…0aa3`, recorded 2026-12-08: NVDA in tx `0xa4ca…48c9` (block 3), WETH in tx `0xed48…51df` (block 4); `isFresh` true for both when recorded; the page applies the 7-day window again on every load, so an old record shows "Re-check needed" | `python -I tools/record_local.py` (starts and stops its own anvil); output in `web/registry.json` and each report's `registryTx` |
