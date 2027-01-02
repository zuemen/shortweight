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
| Same, for the current report's block | Output file identical byte for byte; the test itself takes 0.4 seconds | 150,480,131, re-run at 12:45 UTC on 2026-12-31 after the node had dropped it | Same |
| Fully offline re-run | Fails: forge still asks the node for chain ID and block header | 02:55 UTC | Same, with `--fork-url http://127.0.0.1:9` |
| First full check at the latest block | Through local anvil: 202 seconds; directly against the node: 183 seconds | 02:43, 02:47 UTC | `finished in` from `forge test` |

Command A (history depth):
```bash
R=https://rpc.mainnet.chain.robinhood.com; H=$(cast block-number --rpc-url $R); lo=3600; hi=7200
while [ $((hi-lo)) -gt 100 ]; do m=$(((lo+hi)/2)); if cast balance 0x9D53d5E3bd5E8d4Cbfa6DB1ca238AEA02E651010 --block $((H-m)) --rpc-url $R >/dev/null 2>&1; then lo=$m; else hi=$m; fi; done; echo $lo $hi
```

## 2. NVDA fork check (report `web/reports/NVDA-150480131.json`)

Fork block 150,480,131 (2026-12-31 12:31:38 UTC). To reproduce, follow the second block of "How to reproduce" in the README: load the cache, run `forge test` at the pinned block, then `build_report.py`.

| Figure | Value | Field in the raw JSON |
|---|---|---|
| NVDA held by Morpho | 4,947.813959 NVDA (raw 4947813959192574131815, rounded to 6 decimals in the report) | `holderBalance` |
| Owed as collateral (102 positions) | 4,931.752734 NVDA | `replays[].ledger` |
| Owed to people who supplied NVDA to lend and not borrowed | 16.005173 NVDA, from the 23 markets that lend NVDA | `lendingOwed`; `lendingMarketIds` in `config/NVDA.json` |
| Balance not explained by either | 0.056052 NVDA; cause not identified | `holderBalance` − `ledger` − `lendingOwed` |
| Positions with collateral | 102 (102 from Morpho's events, 102 after re-reading on-chain) | `replays[].positionsTotal` |
| Markets with NVDA as collateral | 20 | `marketIds` in `config/NVDA.json`, from CreateMarket events up to block 150,479,850 |
| Role holders, all roles | 22 role assignments across 20 addresses, all still true under `hasRole` on the fork; 3 addresses hold BURNER_ROLE, 8 hold MINTER_ROLE | `roles`; events read up to block 150,479,850 |
| A1 | FAIL: `burn(address,uint256)` succeeded from 3 of the 20 role-holder addresses tried as caller (first 0x1364…9C08); `adminBurn(address,uint256)` from 1 of 20 (0x957B…74D4); an unprivileged caller failed. Each address is tried once, even if it holds several roles | `results[0]` |
| A2 | PASS: a transfer of 4.947813959192574131 NVDA moved exactly that amount for sender and receiver, for both `transfer` and `transferFrom` | `results[1]` |
| A3 | PASS: no call into the sending or receiving contract during transfer | `results[2]` |
| A4 | WARN: `paused()` reads false; after `pause()` from 0xFCcF…Ab23, a transfer from the holder reverts | `results[3]` |
| A5 | WARN: `updateMultiplier(uint256)` from 0x9290…8143 lowers `uiMultiplier()` from 1001881931119260730 to 901693738007334657 | `results[4]` |
| A6 | WARN: `oraclePaused()` reads false; `pauseOracle()` from 0x7369…4aBC sets it to true | `results[5]` |
| Shortfall per scenario | 0.1%: 4.891762 NVDA (668.19 USDG); 1%: 49.422088 NVDA (6,750.85 USDG); 5%: 247.334646 NVDA (33,784.86 USDG); 10%: 494.725344 NVDA (67,577.38 USDG). Shortfall = max(0, collateral ledger + lending side − balance after burn); it does not depend on the withdrawal order | report `replays[i].shortfall`, `replays[i].shortfallUsdg`; the 5% scenario is also in top-level `shortfall`, `shortfallUsdg` |
| Positions paid less than owed, smallest withdraw first | 0.1%: 0 of 102 (the shortfall falls on lenders); 1%, 5% and 10%: 1 of 102, the largest (3,212.286010 NVDA) | `replays[i].positionsStuck` |
| Positions paid less than owed, largest withdraw first | 0.1%: 0; 1%: 92; 5%: 99; 10%: 100 of 102. Computed from the position list, counting partial withdrawals as Morpho allows them | report `replays[i].positionsShortLargestFirst` |
| Enabled LLTVs | 0, 38.5%, 62.5%, 77%, 86%, 91.5%, 94.5%, 96.5%, 98% (9 from `EnableLltv` events, all true under `isLltvEnabled` on the fork) | `f3.lltvEnabled` |
| Market of the largest position | 1 market (`0x8b16…9c3e`, lends USDG, LLTV 62.5%): supplied 173,699.768675, borrowed 135,807.758561 USDG | `f3.markets` |
| Oracle price | 136595749330185409147281933 (1e24 scale) = 136.60 USDG per NVDA | `f3.markets[0].oraclePrice` |
| Value of Morpho's NVDA | 675,850.36 USDG ≈ 675,850 USD at 1 USDG = 1 USD | report `collateralUsd` |
| Suggested supply cap | 514,134.92 USDG (x = 5%, b = 1%, A = 10,000,000 USDG) | report `supplyCapUsdg` |
| Maximum LLTV for a new market | 62.5% (L0 62.5%, x 5%) | report `maxLtvPct` |
| Guarded market creation | A new 38.5% NVDA market on the fork is blocked by GuardedMarketCreator (AssumptionsViolated). Rule: the guard blocks when the check is not fresh, any assumption FAILs, or A1, A2 or A3 is UNKNOWN; it blocks an LLTV above the suggested maximum, and does not limit LLTV when the check has no suggested maximum | `guardDemo`; [src/GuardedMarketCreator.sol](../src/GuardedMarketCreator.sol) |
| Report hash | 0xf5adf8b880490941663c527d15a5d0490ae4b4b549e0d9d9fcfa1412bc801b86 (SHA-256, excluding `reportHash` and `registryTx`) | report `reportHash`; `tools/tests/test_reports.py` checks that regenerating the report gives the same hash |

Method for the supply cap and LLTV: [supply-cap-method.md](supply-cap-method.md).

### The role list between the two runs

| Figure | Value | Source |
|---|---|---|
| BURNER_ROLE holders over time | 1 from 2026-05-21, 2 from 2026-10-22 19:44 UTC, 3 from 2026-11-10 21:33 UTC; no change since, read 2 January 2027 | `RoleGranted` and `RoleRevoked` events; a fourth address holds the separate ADMIN_BURNER_ROLE behind `adminBurn`, since 21 May; every change to BURNER_ROLE with its transaction in [web/role-history.json](../web/role-history.json) |
| Markets with loans opened while one address held BURNER_ROLE | 30 of 37 | The 30 opened with one MINTER_ROLE holder (two rows below). Both second holders were added on 22 October within four minutes, and one-holder periods of MINTER_ROLE all lie before that and after the first BURNER_ROLE grant |
| MINTER_ROLE holders on 2 December | 3 | `roles` in `out-reports/NVDA-127835253.raw.json` |
| MINTER_ROLE holders on 31 December | 8; the 3 above and 5 more | `roles` in `out-reports/NVDA-150480131.raw.json` |
| When the five were added | 2026-12-07 23:14 to 23:15 UTC, blocks 132,625,640 to 132,626,140 | `RoleGranted` events on the registry 0xe10b…1b00, first [0x106a…6003](https://robinhoodchain.blockscout.com/tx/0x106aefe31df100cc0f4390576df8f82da4d2eb32cbb70afc55de404b76896003) |
| Tokens sharing this registry | 65 of the 357 tokens ever used as collateral in a Morpho market on this chain | `ACCESS_CONTROLLED_REGISTRY()` read on each collateral token in the CreateMarket events, 31 December 2026 |
| Markets opened against those tokens, by the number of addresses that could mint on the day they were opened | 237: 216 with one, 2 with two, 10 with three, 9 with eight | Block of each CreateMarket event, compared with the RoleGranted and RoleRevoked events for MINTER_ROLE |
| Of those, markets with loans outstanding | 37 (30 opened with one, 7 with three): 877,536.11 USDG borrowed | `market(bytes32).totalBorrowAssets`, 31 December 2026, 12:59 UTC |

### Past burns

All read by `python -I tools/burn_history.py` (events only, blocks 0 to 151,750,929, 2 January 2027 11:25 UTC) and stored in [web/burn-history.json](../web/burn-history.json).

| Figure | Value | How |
|---|---|---|
| Burns of the 65 tokens | 282,747 | `Transfer` events to the zero address |
| Addresses they were burned from | 3: 0xa855…3c74 (282,637; no code, holds no role), 0x23e5…34c8 (103) and 0x1364…9c08 (7), both contracts with BURNER_ROLE | `from` of those events; one example transaction for each in the file |
| Burns from Morpho's balance | 0 | Same |
| Tokens whose supply the events do not explain | 0 of 65 | Minted (191,939 events) minus burned equals `totalSupply()` at the same block, compared as whole numbers |
| Share multiplier on 2 January | 0 below 1, 41 at 1, 24 above 1 | `uiMultiplier()`; the present value only, not its history |
| Market openings after a change to the BURNER_ROLE list | 3 of the 215 by a sender who had opened a market before (237 markets, 22 senders) | Sender and block of each `CreateMarket`, compared with every change to BURNER_ROLE. The rule is replayed on paper; the contract in this repo does not have it yet |

Not covered: who runs 0xa855…3c74, and the tokens outside this role registry.

### The earlier run (report `web/reports/NVDA-127835253.json`)

Fork block 127,835,253 (2026-12-02 02:47:11 UTC). This run read collateral only: ledger 5,038.167687 NVDA, balance 5,067.010582 NVDA. The 28.84 NVDA difference was recorded as unexplained. It was tokens supplied to lend: 28.786843 NVDA, rebuilt on 31 December from Morpho's supply, borrow, repay and withdraw events up to that block (the same method gives 16.005173 for the block above, equal to the direct read). So the 5% shortfall published for that block, 224.507634 NVDA, was too low; with the lending side it is 253.294478 NVDA. The report is kept, with a line saying its shortfall is a lower bound.

## 3. WETH control (report `web/reports/WETH-150480880.json`)

| Figure | Value |
|---|---|
| A1 to A5 | All PASS; A6 UNKNOWN (no `oraclePaused` flag on the token) |
| Positions with collateral | 95 (37 markets) |
| Role holders | 0 (no `ACCESS_CONTROLLED_REGISTRY`; the token is a proxy with implementation 0xC6B8…947e, and upgrade rights are outside this check) |
| Guarded market creation | A new 38.5% market is created |
| Report hash | 0x822b2275d64ba9433ccfaad23837ebf15f65e6ee3d18f976faedfa1b65b55239 |

To reproduce: `cp snapshots/rpc-cache/4663/150480880 ~/.foundry/cache/rpc/4663/`, then `SW_CONFIG=config/WETH.json forge test --match-test test_fork_check --fork-url <node> --fork-block-number 150480880 -vv`.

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
| Python tests | 37 unittest cases: 15 for the supply-cap method (`test_f3.py`), 22 for the reports and the config builder (`test_reports.py`) | `python -I -m unittest discover -s tools/tests -p "test_*.py"` |
| Supply-cap worked example in the tests | 114,122.6 USDG (k = 0.87625) | `test_doc_example` |
| Page width | At 320, 375, 414 and 768 px, `scrollWidth` equals the viewport (no horizontal scroll); 0 console errors in the main flow | Playwright |
| Local registry | ShortweightRegistry on anvil (chain 31337) at `0x5FbD…0aa3`, recorded 2026-12-31: four checks, two for NVDA and two for WETH; for each token only the latest is fresh. The page applies the 7-day window again on every load, so an old record shows "Re-check needed" | `python -I tools/record_local.py` (starts and stops its own anvil); output in `web/registry.json` and each report's `registryTx` |
