# Deploying to a public testnet

Nothing is deployed yet. These steps are for the build period (from 8 February 2027). They were run on a local anvil chain on 2 January 2027, not on a public network.

| | Arbitrum Sepolia | Robinhood Chain testnet |
|---|---|---|
| Chain ID | 421614 | 46630 |
| RPC | `https://sepolia-rollup.arbitrum.io/rpc` | `https://rpc.testnet.chain.robinhood.com` |
| Morpho Blue at `0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb` | no code | no code |

Both answers were read with `cast chain-id` and `cast code` on 2 January 2027. Because Morpho is not there, the guard is given a stand-in (`MockMorpho` from the tests). Say so wherever the address is shown: a market "created" there is an entry in our stand-in, not a Morpho market.

## Before you start

- A new wallet that holds test coins only. Import its key yourself with `cast wallet import shortweight-test --interactive`; it is stored encrypted, and no key goes into a command, a file of this repo or a chat.
- Test coins for gas on both networks.

## Steps

`$RPC` is the address in the table, `$ME` your test address. On a public testnet `$AUTH` is `--account shortweight-test`; on local anvil it is `--unlocked`.

```bash
forge create src/ShortweightRegistry.sol:ShortweightRegistry --rpc-url $RPC --from $ME $AUTH --broadcast --constructor-args $ME
forge create test/GuardedMarketCreator.t.sol:MockMorpho --rpc-url $RPC --from $ME $AUTH --broadcast
# the guard: stand-in, registry, a check is good for 7 days, A1 to A3 must be known
forge create src/GuardedMarketCreator.sol:GuardedMarketCreator --rpc-url $RPC --from $ME $AUTH --broadcast \
  --constructor-args $MORPHO $REGISTRY 604800 3
cast send $REGISTRY "setChecker(address,bool)" $ME true --rpc-url $RPC --from $ME $AUTH
```

Then record a report (the call is built in [tools/record_local.py](../tools/record_local.py)) and ask the guard:

```bash
cast call $GUARD "canCreate(address,uint256)(bool,bytes)" $TOKEN 385000000000000000 --rpc-url $RPC
```

Before any check is recorded the answer has to be `false` with `NoFreshCheck` (`0x` + `cast sig "NoFreshCheck(address)"`). After NVDA's report it is `false` with `AssumptionsViolated`, after WETH's it is `true`.

## After

1. Verify the source of all three contracts on the network's explorer.
2. Write addresses, transaction hashes and the date into the README, and mark the stand-in.
3. Read `canCreate` again from a second RPC or from the explorer.
