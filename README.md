# Shortweight

Shortweight checks a token against the lending protocol's own written token assumptions, on a fork of the chain, before anyone lists it as collateral.

Built for the Arbitrum Open House São Paulo Online Buildathon. Chinese version: [docs/zh/README.md](docs/zh/README.md).

## The problem

An approval has no expiry date. The list of addresses that can burn the collateral does change, and nothing tells the lender.

| | |
|---|---|
| **1 → 3** | addresses holding the role behind `burn` on Robinhood Chain's NVDA stock token. One until 22 October 2026, two from then, three since 10 November |
| **247.33 NVDA** | missing from Morpho if one of them burns 5% of what it holds (33,784.86 USDG, shown on a fork) |
| **30 of 37** | Morpho markets with loans outstanding that were opened when only one address held that role |

Sources and dates: [docs/sources.md](docs/sources.md). **The power has not been used against a lender.** We read all 282,747 burns of the 65 tokens under the same role list, from the first block to 2 January 2027: every one took tokens from one of three addresses, and none from Morpho.

For tokenized stocks the control is by design. Robinhood's prospectus supplement of 9 November 2026 lets the issuer pass on costs in ways that "may include proportionately reducing the number of Products held by such Investors" ([supplement, p. 1](https://cdn.robinhood.com/assets/robinhood/legal/rhj_base_prospectus_supplement_09_november_2026.pdf)). We have not seen it applied.

Lending protocols assume this does not happen. Morpho Blue's interface file states what a collateral token must do:

> The token balance of Morpho should only decrease on `transfer` and `transferFrom`. In particular, tokens with burn functions are not supported.
>
> [IMorpho.sol, L108-109](https://github.com/morpho-org/morpho-blue/blob/27dce71d3654fbd9d0816b3714cec8eb26290b22/src/interfaces/IMorpho.sol#L104-L120)

Morpho Blue is permissionless, so nothing on-chain enforces this. Anyone can create a market for any token, and curators choose what to list.

The NVDA stock token on Robinhood Chain has `burn(address,uint256)`. At fork block 150,480,131 (2026-12-31), Morpho held 4,947.81 NVDA: 4,931.75 as collateral in 102 positions and 16.01 that people had supplied to lend. Three of the token's role holders could call `burn` against that balance.

On the fork, a 5% burn leaves Morpho 247.33 NVDA short of what it owes (33,784.86 USDG at the market's oracle price). Morpho pays partial withdrawals, so the missing tokens fall on whoever withdraws last: 1 of the 102 positions if the smallest go first, 99 if the largest do. The order changes who is short, not how much is missing.

The list of people who can do this changes too. The role behind `burn` had one holder from 21 May 2026, a second from 22 October and a third from 10 November. The same role registry covers 65 of the tokens used as collateral on Morpho on this chain. Of the 237 markets opened against them, 37 had loans outstanding on 31 December, 877,536 USDG in all; 30 of the 37 were opened while one address held the role. The list of addresses that can mint moved as well, from three to eight on 7 December, five days after our first check. None of the six checks below covers minting.

Adding operators is ordinary business for an issuer. The point is that an approval describes the list as it was on the day it was given, a Morpho market cannot be changed after it is created, and nothing tells the lender when the list changes.

The burn function is an issuer control behind the token's role registry. This is a capability shown on a fork, and so far it is only that.

We looked for it in the past. Up to block 151,750,929 (2 January 2027) the 65 tokens were burned 282,747 times, from three addresses: 282,637 times from one plain account, and 110 times from two contracts that hold the role themselves. Minted minus burned equals the total supply of all 65 tokens to the last unit, so no burn is missing from that count. The chain does not say who runs the plain account. The same file answers how often a rule that stops only when the list has changed would speak up: 3 times in the 215 markets opened by someone who had opened one before ([web/burn-history.json](web/burn-history.json), [tools/burn_history.py](tools/burn_history.py)).

The token is not broken. It does what its issuer designed it to do. The gap is that a lender's written assumptions and a token's actual capabilities are never checked against each other before listing.

### How this differs from existing work

| Work | What it does | What it leaves open |
|---|---|---|
| Audit findings where a vault's recorded balance and its real token balance drift apart ([example: Immunefi, Alchemix v3](https://reports.immunefi.com/alchemix-v3/57544-sc-high-mytsharesdeposited-is-not-reduced-upon-fee-transfers-to-protocol)) | Treats a gap between recorded and real balances as a known class of bug in vault accounting | A review item; not run against a lender's live positions |
| LlamaRisk listing assessments for Aave ([Aave governance thread](https://governance.aave.com/t/coinbase-b20-equities-on-base-assessments/25690)) | Manual review that cites the prospectus page by page; the thread also collects re-evaluations after material changes | Manual, written for Coinbase B20 equities on Aave and Base |
| Lendora, an earlier HackQuest Arbitrum project ([project page](https://arbitrum-nyc.hackquest.io/projects/Lendora)) | Stock lending on Morpho Blue on Robinhood Chain; adds a volatility buffer to the price ahead of earnings | Scheduled market events, not issuer changes to balances |
| Shortweight | Takes the protocol's own written assumptions, runs them on a fork against the issuer's actual role holders, replays withdrawals, and stores a result that a market-creation contract can read | |

## How it works

1. **Assumption checks (A1 to A6).** [test/checks/AssumptionChecks.sol](test/checks/AssumptionChecks.sol) turns four of Morpho's written token assumptions into checks: A1 balance only decreases on transfer (Morpho Blue IMorpho.sol L108-109), A2 exact amount on transfer (L111-112), A3 no re-entry (L110), and A4 transfers must not revert (L117-120, the liveness section). Two more checks cover issuer capabilities: A5 the share multiplier can go down, and A6 the oracle pause flag is advisory. The checks run against any token and any holder address on a fork.
2. **Withdrawal replay.** On the fork, a role holder burns 0.1%, 1%, 5% or 10% of Morpho's balance. Every position then withdraws, smallest first, and the report counts who is paid less than they are owed and how many tokens are missing, including tokens owed to people who supplied them to lend.
3. **Suggested limits.** [tools/shortweight_f3.py](tools/shortweight_f3.py) computes a what-if supply cap in USDG and a maximum LLTV for a new market. Every number comes with its formula and inputs; anything that cannot be read is reported as Unknown. Method: [docs/supply-cap-method.md](docs/supply-cap-method.md).
4. **Registry.** [src/ShortweightRegistry.sol](src/ShortweightRegistry.sol) stores each check, counts violations on-chain from the per-assumption results, and keeps a hash of the role holders. `isFresh` returns false once a checker attests a different role-holder hash or the check expires. Someone has to re-run the role lookup and report it; nothing on-chain detects a role change by itself.
5. **Guarded market creation.** [src/GuardedMarketCreator.sol](src/GuardedMarketCreator.sol) calls Morpho's `createMarket` only when the token has a fresh check, no FAIL, no UNKNOWN on A1 to A3, and an LLTV within the suggested maximum. If the check has no suggested maximum, LLTV is not limited. A token that Morpho does not hold yet gets A1 UNKNOWN (the check needs a holder with a balance), so the guard blocks it.
6. **Report page.** [web/](web/) reads the precomputed report JSON and shows three views: Check, Report and Registry.

### Results

| | NVDA (block 150,480,131) | WETH control (block 150,480,880) |
|---|---|---|
| Assumptions violated | 1 of 6 (A1 FAIL) | 0 of 6 |
| A4 / A5 / A6 | WARN / WARN / WARN | PASS / PASS / UNKNOWN |
| Shortfall after a 5% burn | 247.33 NVDA (33,784.86 USDG) | Not applicable (no burn function) |
| Positions paid less than owed after a 5% burn | 1 of 102 if the smallest withdraw first, 99 if the largest do | Not applicable |
| Maximum LLTV for a new market | 62.5% | Unknown |
| GuardedMarketCreator on a new market | Blocked (AssumptionsViolated) | Created |

A supply cap is not in this table on purpose. It depends on what a lender counts as lost, and the two ways we compute give 127,901.21 and 514,134.92 USDG from the same block and the same example inputs. Neither is advice to list: this token fails A1, and the guard blocks a new market for it. Both, with every input: [docs/supply-cap-method.md](docs/supply-cap-method.md).

The maximum LLTV of 62.5% equals the LLTV of the existing market that holds the largest position. After a 5% burn, collateral value is still above borrowing power; the problem is the withdrawal queue.

NVDA report hash (SHA-256 of the report JSON): `0xf5adf8b880490941663c527d15a5d0490ae4b4b549e0d9d9fcfa1412bc801b86`. Every figure and the command that reproduces it: [docs/sources.md](docs/sources.md).

## Why Arbitrum

- **Robinhood Chain is an Arbitrum chain.** "Robinhood Chain is an Arbitrum Layer-2 Chain built on Ethereum." ([Robinhood Chain docs](https://docs.robinhood.com/chain/connecting)). Its stock tokens are the tokens being checked, and every fork in this repo is Robinhood Chain mainnet (chain ID 4663). [test/fork/ForkCheck.t.sol](test/fork/ForkCheck.t.sol) skips on any other chain.
- **Stock tokens have issuer controls that ordinary ERC-20 tokens do not.** Each stock token exposes `uiMultiplier()` and an oracle pause flag ([stock tokens](https://docs.robinhood.com/chain/stock-tokens), [oracles and price feeds](https://docs.robinhood.com/chain/oracles-and-price-feeds)). A5 shows a role holder lowering the multiplier on the fork; A6 shows the oracle pause flag being switched on. Role holders are read from each token's `ACCESS_CONTROLLED_REGISTRY` ([tools/make_config.py](tools/make_config.py)).
- **Morpho Blue already lists these tokens on Robinhood Chain.** NVDA alone is collateral in 20 Morpho markets on chain 4663. The checks read positions, LLTVs and oracle prices from the live Morpho deployment at the fork block.
- **USDG.** Paxos issues USDG on Arbitrum One and Robinhood Chain ([Global Dollar](https://globaldollar.com/global-dollar)). The affected NVDA markets lend USDG, so supply caps and exposures are priced in USDG ([tools/build_report.py](tools/build_report.py)), and the registry stores `supplyCapUsdg` on-chain.
- **Deployment targets: Arbitrum Sepolia and Robinhood Chain testnet.** Not deployed yet; planned for the build period, with the steps in [docs/deploy.md](docs/deploy.md). Morpho Blue has no code at its usual address on either testnet (read 2 January 2027), so a demo there needs a labelled stand-in. The contracts are plain Solidity and run on any Arbitrum chain. Both testnets have an official USDG deployment ([Paxos USDG testnet addresses](https://docs.paxos.com/guides/stablecoin/usdg/testnet)).

## How to reproduce

```bash
git submodule update --init --recursive
forge test                                                     # unit, invariant and mutation tests
python -I -m unittest discover -s tools/tests -p "test_*.py"   # supply-cap method and report reproducibility

# Re-run the NVDA fork check at the report's block.
# The public node drops old state after about 11 minutes, so the repo ships Foundry's state cache.
mkdir -p ~/.foundry/cache/rpc/4663 && cp snapshots/rpc-cache/4663/150480131 ~/.foundry/cache/rpc/4663/
SW_CONFIG=config/NVDA.json forge test --match-test test_fork_check \
  --fork-url https://rpc.mainnet.chain.robinhood.com --fork-block-number 150480131 -vv
python -I tools/build_report.py out-reports/NVDA-150480131.raw.json

# Check a new token at a recent block (finish within about 10 minutes). Markets, positions and role holders are read
# from chain events, so no API key or indexer is needed; the config takes about 35 seconds.
python -I tools/make_config.py <token address> <SYMBOL>
SW_CONFIG=config/<SYMBOL>.json forge test --match-test test_fork_check \
  --fork-url https://rpc.mainnet.chain.robinhood.com --fork-block-number <latest block minus 30> -vv

# Record the reports in a registry on a local anvil chain, then open the page
python -I tools/record_local.py
cd web && python -m http.server 8765        # http://127.0.0.1:8765/
```

On Windows, solc fails when the project path contains non-ASCII characters (`os error 232`). Clone into an ASCII-only path.

## Quality checks

| Check | Result |
|---|---|
| Mutation testing | 8 token variants, 8 of 8 caught ([out-reports/mutation.json](out-reports/mutation.json)) |
| Foundry tests | 45 passed, 0 failed, 1 skipped (the fork check without `SW_CONFIG`) |
| Python tests | 41 passed |
| Line coverage of src/ | 100% (97/97) |
| Branch coverage of src/ | 100% (22/22) |
| Registry invariants | 3, each 128 runs × depth 32, 0 reverts |
| Slither 0.11.6 | 0 high, 0 medium, 3 low |

Raw output: [docs/quality.md](docs/quality.md).

## Roadmap

| Now | Next |
|---|---|
| Burn-style functions are probed by name (`burn`, `adminBurn`, `burnFrom`) and a 30-day time jump to catch balances that shrink without a transfer. | Discover balance-reducing selectors from verified source. |
| One token per run. | Batch run over every stock token used as Morpho collateral. |
| Checks cover the code at the fork block. | Re-check automatically when a proxy upgrades. |
| Results are recorded on a local chain. | Public deployment with verified source on an Arbitrum chain. |
| Replaying an old block needs the public node for chain ID and block headers. | Fully offline replay from a pinned state file. |

## Limitations

- **The guard does not yet act on a changed list for a token like NVDA.** It refuses any token with a FAIL, and NVDA fails A1 on any day, so the answer is the same before and after the list changes. A changed list makes a difference today only for a token that passes: its check stops being fresh once a checker reports the new list. Letting a curator accept a known list, and refusing when that list changes, is not built.
- Role holders are read only from the token's `ACCESS_CONTROLLED_REGISTRY`. Owner, proxy admin and bridge gateway rights are not in the list. For WETH, PASS on A1 means no role registry was found.
- Positions and role holders come from the config query at block 150,479,850 and are re-read at fork block 150,480,131. At the fork block Morpho holds 0.06 NVDA more than everything it owes; the cause has not been identified.
- Reports made before 31 December 2026 counted collateral only and missed tokens supplied to lend, so their shortfall is too low. For the 2 December run that was 224.51 NVDA; the missing side was another 28.79. The older report is kept and says so.
- The registry has a single owner, who adds and removes checkers. Any checker can record a check for any token.
- Pause and balance-reducing functions are found by name (`pause`, `freeze`, `burn`, `adminBurn`, `burnFrom`, `updateMultiplier`). A function with another name could be missed.

## Before and during the buildathon

The terms allow existing work that is extended during the buildathon. The repository was created on 2026-11-12 (skeleton: README, CI, PII scan); the checks, contracts and report page were written from 2026-12-02, before the build period. Everything up to that point will be tagged `pre-ArbitrumSP2027` before the build period opens on 2027-02-08, so the buildathon work can be compared with `git diff pre-ArbitrumSP2027..HEAD --stat`.

Existing before the buildathon: the assumption checks, the withdrawal replay, the supply-cap method, both contracts, and the report page. Fork research done before the repository existed is not included here.

Planned for the build period (the final scope is set before it opens): public deployment with verified source on Arbitrum Sepolia and Robinhood Chain testnet, a guarded market demo that references the official testnet USDG, L2 block numbers from ArbSys in the registry, and a comparison of each stock token's Chainlink feed with the Morpho market oracle.

## Credits and license

- License: MIT, see [LICENSE.md](LICENSE.md).
- Third-party components: forge-std (MIT / Apache-2.0) and IBM Plex fonts (SIL OFL 1.1). Details in [docs/third-party.md](docs/third-party.md).
- AI tools: [docs/ai-use.md](docs/ai-use.md).
