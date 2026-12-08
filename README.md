# Shortweight

Shortweight checks a token against the lending protocol's own written token assumptions, on a fork of the chain, before anyone lists it as collateral.

Built for the Arbitrum Open House São Paulo Online Buildathon. Chinese version: [docs/zh/README.md](docs/zh/README.md).

## The problem

Morpho Blue's interface file states what a collateral token must do:

> The token balance of Morpho should only decrease on `transfer` and `transferFrom`. In particular, tokens with burn functions are not supported.
>
> [IMorpho.sol, L108-109](https://github.com/morpho-org/morpho-blue/blob/27dce71d3654fbd9d0816b3714cec8eb26290b22/src/interfaces/IMorpho.sol#L104-L120)

Morpho Blue is permissionless, so nothing on-chain enforces this. Anyone can create a market for any token, and curators choose what to list.

The NVDA stock token on Robinhood Chain has `burn(address,uint256)`. At fork block 127,835,253 (2026-12-02), the token's role holders could call it against Morpho's balance. At that block Morpho held 5,067.01 NVDA across 95 positions with collateral. If the issuer burns 5% of that balance, 94 positions withdraw in full and the largest one (3,212.29 NVDA) cannot.

The token is not broken. It does what its issuer designed it to do. The gap is that a lender's written assumptions and a token's actual capabilities are never checked against each other before listing.

## How it works

1. **Assumption checks (A1 to A6).** [test/checks/AssumptionChecks.sol](test/checks/AssumptionChecks.sol) turns Morpho's token assumptions (A1 balance only decreases on transfer, A2 exact amount, A3 no re-entry) and three issuer capabilities (A4 pause or freeze, A5 multiplier can go down, A6 oracle pause flag) into checks that run against any token and any holder address on a fork.
2. **Withdrawal replay.** On the fork, a role holder burns 0.1%, 1%, 5% or 10% of Morpho's balance. Every position then withdraws, smallest first, and the report counts who cannot.
3. **Suggested limits.** [tools/shortweight_f3.py](tools/shortweight_f3.py) computes a suggested supply cap in USDG and a maximum LLTV for a new market. Every number comes with its formula and inputs; anything that cannot be read is reported as Unknown. Method: [docs/supply-cap-method.md](docs/supply-cap-method.md).
4. **Registry.** [src/ShortweightRegistry.sol](src/ShortweightRegistry.sol) stores each check, counts violations on-chain from the per-assumption results, and keeps a hash of the role holders. `isFresh` returns false once the role-holder list changes or the check expires.
5. **Guarded market creation.** [src/GuardedMarketCreator.sol](src/GuardedMarketCreator.sol) calls Morpho's `createMarket` only when the token has a fresh check, no failed assumption, and an LLTV within the suggested maximum.
6. **Report page.** [web/](web/) reads the precomputed report JSON and shows three views: Check, Report and Registry.

### Results

| | NVDA (block 127,835,253) | WETH control (block 127,838,612) |
|---|---|---|
| Assumptions violated | 1 of 6 (A1 FAIL) | 0 of 6 |
| A4 / A5 / A6 | WARN / WARN / WARN | PASS / PASS / UNKNOWN |
| Positions that cannot withdraw after a 5% burn | 1 of 95, 3,212.29 NVDA | Not applicable (no burn function) |
| Suggested supply cap (example inputs) | 118,125.72 USDG | Unknown |
| Maximum LLTV for a new market | 62.5% | Unknown |
| GuardedMarketCreator on a new market | Blocked (AssumptionsViolated) | Created |

Every figure and the command that reproduces it: [docs/sources.md](docs/sources.md).

## Why Arbitrum

- **Robinhood Chain is an Arbitrum chain.** "Robinhood Chain is an Arbitrum Layer-2 Chain built on Ethereum." ([Robinhood Chain docs](https://docs.robinhood.com/chain/connecting)). Its stock tokens are the tokens being checked, and every fork in this repo is Robinhood Chain mainnet (chain ID 4663). [test/fork/ForkCheck.t.sol](test/fork/ForkCheck.t.sol) skips on any other chain.
- **Stock tokens have issuer controls that ordinary ERC-20 tokens do not.** Each stock token exposes `uiMultiplier()` and an oracle pause flag ([stock tokens](https://docs.robinhood.com/chain/stock-tokens), [oracles and price feeds](https://docs.robinhood.com/chain/oracles-and-price-feeds)). A5 shows a role holder lowering the multiplier on the fork; A6 shows the oracle pause flag being switched on. Role holders are read from each token's `ACCESS_CONTROLLED_REGISTRY` ([tools/make_config.py](tools/make_config.py)).
- **Morpho Blue already lists these tokens on Robinhood Chain.** NVDA alone is collateral in 20 Morpho markets on chain 4663. The checks read positions, LLTVs and oracle prices from the live Morpho deployment at the fork block.
- **USDG.** Paxos issues USDG on Arbitrum One and Robinhood Chain ([Global Dollar](https://globaldollar.com/global-dollar)). The affected NVDA markets lend USDG, so supply caps and exposures are priced in USDG ([tools/build_report.py](tools/build_report.py)), and the registry stores `supplyCapUsdg` on-chain.
- **Deployment target: to be confirmed.** The contracts are plain Solidity and run on any Arbitrum chain. Candidates are Robinhood Chain testnet and Arbitrum Sepolia; both have an official USDG deployment.

## How to reproduce

```bash
git submodule update --init --recursive
forge test                                                     # unit, invariant and mutation tests
python -I -m unittest discover -s tools/tests -p "test_*.py"   # supply-cap method and report reproducibility

# Re-run the NVDA fork check at the report's block.
# The public node drops old state after about 11 minutes, so the repo ships Foundry's state cache.
mkdir -p ~/.foundry/cache/rpc/4663 && cp snapshots/rpc-cache/4663/127835253 ~/.foundry/cache/rpc/4663/
SW_CONFIG=config/NVDA.json forge test --match-test test_fork_check \
  --fork-url https://rpc.mainnet.chain.robinhood.com --fork-block-number 127835253 -vv
python -I tools/build_report.py out-reports/NVDA-127835253.raw.json

# Check a new token at a recent block (finish within about 10 minutes)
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
| Line coverage of src/ | 100% (93/93) |
| Branch coverage of src/ | 100% (20/20) |
| Registry invariants | 3, each 128 runs × depth 32, 0 reverts |
| Slither 0.11.6 | 0 high, 0 medium, 3 low |

Raw output: [docs/quality.md](docs/quality.md) (commit d129875).

## Roadmap

| Now | Next |
|---|---|
| Burn-style functions are probed by name (`burn`, `adminBurn`, `burnFrom`) plus a 30-day time jump. | Discover balance-reducing selectors from verified source. |
| One token per run. | Batch run over every stock token used as Morpho collateral. |
| Checks cover the code at the fork block. | Re-check automatically when a proxy upgrades. |
| Results are recorded on a local chain. | Public deployment with verified source on an Arbitrum chain. |
| Replaying an old block needs the public node for chain ID and block headers. | Fully offline replay from a pinned state file. |

## Before and during the buildathon

The terms allow existing work that is extended during the buildathon. Shortweight started on 2026-12-02, before the build period. Everything up to that point will be tagged `pre-ArbitrumSP2027` before the build period opens on 2027-02-08, so the buildathon work can be compared with `git diff pre-ArbitrumSP2027..HEAD --stat`.

Existing before the buildathon: the assumption checks, the withdrawal replay, the supply-cap method, both contracts, the report page, and the earlier fork research scripts.

Planned for the build period: public deployment with verified source on an Arbitrum chain, a guarded market demo that references the official testnet USDG, L2 block numbers from ArbSys in the registry, and a comparison of each stock token's Chainlink feed with the Morpho market oracle.

## Credits and license

- License: see [LICENSE.md](LICENSE.md).
- Third-party components: forge-std (MIT / Apache-2.0) and IBM Plex fonts (SIL OFL 1.1). Details in [docs/third-party.md](docs/third-party.md).
- AI tools: [docs/ai-use.md](docs/ai-use.md).
