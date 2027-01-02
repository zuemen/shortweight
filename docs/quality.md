# Quality checks

## Re-measured on 2026-12-31

forge 1.7.1, solc 0.8.28. `src/` has not changed since the measurement below, so its coverage and Slither results still apply. What changed is the fork check, the report builder and the config builder.

| Check | Result |
|---|---|
| `forge test` | 45 passed, 0 failed, 1 skipped (46 total) |
| Python tests | 41 passed (15 in `test_f3.py`, 22 in `test_reports.py`, 4 in `test_burn_history.py`) |
| Fork check, NVDA at block 150,480,131 | Passed in 49 seconds against the public node |
| Fork check, WETH at block 150,480,880 | Passed in 27 seconds against the public node |
| Independent recomputation | A separate script that adds up balances without a fork gives the same 5% shortfall, 247.334646 NVDA |

## Re-measured at commit 0569cc8

Measured on 2026-12-08 at commit 0569cc8 with forge 1.7.1, slither 0.11.6 and solc 0.8.28. The commit that adds this section changes documentation only. The fork check skips without `SW_CONFIG`, so no node was used.

| Check | Result |
|---|---|
| `forge test` | 45 passed, 0 failed, 1 skipped (46 total) |
| Coverage of src/ | Lines 100% (97/97), statements 100% (118/118), branches 100% (22/22), functions 100% (19/19) |
| Slither (high, medium and low only) | 0 high, 0 medium, 3 low; same three findings as below |
| Python tests | 32 passed (15 in `test_f3.py`, 17 in `test_reports.py`) |

`forge test`, per suite:

```
Ran 1 test for test/fork/ForkCheck.t.sol:ForkCheckTest
[SKIP] test_fork_check() (gas: 0)
Suite result: ok. 0 passed; 0 failed; 1 skipped; finished in 1.86ms (242.20µs CPU time)
Ran 17 tests for test/GuardedMarketCreator.t.sol:GuardedMarketCreatorTest
Suite result: ok. 17 passed; 0 failed; 0 skipped; finished in 11.43ms (35.23ms CPU time)
Ran 2 tests for test/Mutation.t.sol:MutationTest
Suite result: ok. 2 passed; 0 failed; 0 skipped; finished in 235.12ms (259.95ms CPU time)
Ran 23 tests for test/ShortweightRegistry.t.sol:ShortweightRegistryTest
[PASS] testFuzz_violatedMatchesFails(uint8,uint256) (runs: 256, μ: 309478, ~: 302907)
Suite result: ok. 23 passed; 0 failed; 0 skipped; finished in 1.32s (122.39ms CPU time)
Ran 3 tests for test/ShortweightRegistry.invariant.t.sol:ShortweightRegistryInvariantTest
[PASS] invariant_freshMatchesDefinition() (runs: 128, calls: 4096, reverts: 0)
[PASS] invariant_roleChangeMeansNotFresh() (runs: 128, calls: 4096, reverts: 0)
[PASS] invariant_violatedEqualsFails() (runs: 128, calls: 4096, reverts: 0)
Suite result: ok. 3 passed; 0 failed; 0 skipped; finished in 1.34s (3.88s CPU time)
Ran 5 test suites in 1.61s (3.50s CPU time): 45 tests passed, 0 failed, 1 skipped (46 total tests)
```

`forge coverage --no-match-coverage "test|script|lib" --ir-minimum`:

```
╭------------------------------+-----------------+-------------------+-----------------+-----------------╮
| File                         | % Lines         | % Statements      | % Branches      | % Funcs         |
+========================================================================================================+
| src/GuardedMarketCreator.sol | 100.00% (25/25) | 100.00% (29/29)   | 100.00% (7/7)   | 100.00% (5/5)   |
|------------------------------+-----------------+-------------------+-----------------+-----------------|
| src/ShortweightRegistry.sol  | 100.00% (72/72) | 100.00% (89/89)   | 100.00% (15/15) | 100.00% (14/14) |
|------------------------------+-----------------+-------------------+-----------------+-----------------|
| Total                        | 100.00% (97/97) | 100.00% (118/118) | 100.00% (22/22) | 100.00% (19/19) |
╰------------------------------+-----------------+-------------------+-----------------+-----------------╯
```

`python -m slither . --filter-paths "lib/|test/" --exclude-informational --exclude-optimization`:

```
Detector: missing-zero-check
ShortweightRegistry.transferOwnership(address).to (src/ShortweightRegistry.sol#111) lacks a zero-check on :
		- pendingOwner = to (src/ShortweightRegistry.sol#112)
Detector: reentrancy-events
Reentrancy in GuardedMarketCreator.createMarket(MarketParams) (src/GuardedMarketCreator.sol#54-59):
	External calls:
	- morpho.createMarket(p) (src/GuardedMarketCreator.sol#56)
	Event emitted after the call(s):
	- MarketCreatedWithCheck(id,p.collateralToken,c.reportHash) (src/GuardedMarketCreator.sol#58)
Detector: timestamp
ShortweightRegistry.isFresh(address,uint256) (src/ShortweightRegistry.sol#179-185) uses timestamp for comparisons
	Dangerous comparisons:
	- block.timestamp - c.recordedAt > maxAge (src/ShortweightRegistry.sol#183)
INFO:Slither:. analyzed (3 contracts with 76 detectors), 3 result(s) found
```

Everything below is the earlier measurement, kept as it was.

## Earlier measurement (commit c259e8f)

Measured at commit c259e8f with forge 1.7.1, slither 0.11.6 and solc 0.8.28. The fork check `test_fork_check` skips when `SW_CONFIG` is not set, so no node was used.

## Summary

| Check | Result |
|---|---|
| Line coverage of src/ (`forge coverage`) | 100% (93/93); branches 100% (20/20) |
| ShortweightRegistry invariants | 3, each 128 runs × depth 32 (4,096 calls, 0 reverts) |
| Slither | 0 high, 0 medium, 3 low, 1 informational |

## Invariants

[test/ShortweightRegistry.invariant.t.sol](../test/ShortweightRegistry.invariant.t.sol). The handler calls `record` (writes a check; the role-holder hash is drawn from 4 values so repeats are common), `attest` (reports the current role holders) and `warp` (moves time forward 0 to 3 days). Shadow variables track the role-holder hash at check time and now.

- `invariant_roleChangeMeansNotFresh`: if the current role-holder hash differs from the one stored with the check, `isFresh` is false. With no check, `isFresh` is false.
- `invariant_freshMatchesDefinition`: `isFresh` is true exactly when the check has not expired and the role holders are unchanged.
- `invariant_violatedEqualsFails`: the stored violation count equals the number of FAIL results.

## forge test

```
Ran 1 test for test/fork/ForkCheck.t.sol:ForkCheckTest
[SKIP] test_fork_check() (gas: 0)
Suite result: ok. 0 passed; 0 failed; 1 skipped; finished in 1.49ms (161.70µs CPU time)
Ran 8 tests for test/GuardedMarketCreator.t.sol:GuardedMarketCreatorTest
[PASS] test_blocksLltvAboveSuggestion() (gas: 283131)
[PASS] test_blocksWhenAnyFail() (gas: 291468)
[PASS] test_blocksWhenRoleHoldersChanged() (gas: 281926)
[PASS] test_blocksWhenStale() (gas: 277762)
[PASS] test_blocksWithoutCheck() (gas: 17653)
[PASS] test_canCreate_reportsReason() (gas: 552091)
[PASS] test_createsWhenAllPass() (gas: 425673)
[PASS] test_warnDoesNotBlock() (gas: 424813)
Suite result: ok. 8 passed; 0 failed; 0 skipped; finished in 4.52ms (5.35ms CPU time)
Ran 23 tests for test/ShortweightRegistry.t.sol:ShortweightRegistryTest
[PASS] testFuzz_violatedMatchesFails(uint8,uint256) (runs: 256, μ: 309704, ~: 302846)
[PASS] test_attest_beforeAnyCheck_notChanged() (gas: 44886)
[PASS] test_attest_onlyChecker() (gas: 13014)
[PASS] test_checkAt_outOfRange() (gas: 16583)
[PASS] test_constructor_rejectsZeroOwner() (gas: 36892)
[PASS] test_history_keepsOrder() (gas: 539992)
[PASS] test_isFresh_expires() (gas: 297395)
[PASS] test_isFresh_falseAfterRoleHoldersChange() (gas: 298547)
[PASS] test_isFresh_falseWithoutCheck() (gas: 10255)
[PASS] test_isFresh_newCheckRestoresFreshness() (gas: 530718)
[PASS] test_isFresh_sameRolesStaysFresh() (gas: 296315)
[PASS] test_latestCheck_revertsWhenNone() (gas: 16501)
[PASS] test_ownership_twoStep() (gas: 34938)
[PASS] test_record_allowsSixtyFour() (gas: 325020)
[PASS] test_record_countsFailsItself() (gas: 312319)
[PASS] test_record_emitsEvent() (gas: 293109)
[PASS] test_record_onlyChecker() (gas: 15490)
[PASS] test_record_rejectsBadStatus() (gas: 19180)
[PASS] test_record_rejectsBadTotal() (gas: 24766)
[PASS] test_record_rejectsStatusBeyondTotal() (gas: 20168)
[PASS] test_record_rejectsZeroStatus() (gas: 19508)
[PASS] test_record_rejectsZeroToken() (gas: 15885)
[PASS] test_setChecker_onlyOwner_andRevoke() (gas: 31100)
Suite result: ok. 23 passed; 0 failed; 0 skipped; finished in 32.44ms (45.75ms CPU time)
Ran 2 tests for test/Mutation.t.sol:MutationTest
[PASS] test_baseline_noFalsePositive() (gas: 7350248)
[PASS] test_mutants_allCaught_writeScore() (gas: 54816181)
Suite result: ok. 2 passed; 0 failed; 0 skipped; finished in 226.83ms (260.33ms CPU time)
Ran 3 tests for test/ShortweightRegistry.invariant.t.sol:ShortweightRegistryInvariantTest
[PASS] invariant_freshMatchesDefinition() (runs: 128, calls: 4096, reverts: 0)
[PASS] invariant_roleChangeMeansNotFresh() (runs: 128, calls: 4096, reverts: 0)
[PASS] invariant_violatedEqualsFails() (runs: 128, calls: 4096, reverts: 0)
Suite result: ok. 3 passed; 0 failed; 0 skipped; finished in 1.00s (2.92s CPU time)
Ran 5 test suites in 1.01s (1.27s CPU time): 36 tests passed, 0 failed, 1 skipped (37 total tests)
```

## forge coverage (`forge coverage --report summary`)

The two files under src/ are the measured contracts. Rows under test/ are test helpers; the fork branches of AssumptionChecks only run during a fork check.

```
╭-----------------+----------+-------+---------+----------╮
| Contract        | Selector | Calls | Reverts | Discards |
+=========================================================+
| RegistryHandler | attest   | 1385  | 0       | 0        |
|-----------------+----------+-------+---------+----------|
| RegistryHandler | record   | 1386  | 0       | 0        |
|-----------------+----------+-------+---------+----------|
| RegistryHandler | warp     | 1325  | 0       | 0        |
╰-----------------+----------+-------+---------+----------╯

[PASS] invariant_roleChangeMeansNotFresh() (runs: 128, calls: 4096, reverts: 0)

╭-----------------+----------+-------+---------+----------╮
| Contract        | Selector | Calls | Reverts | Discards |
+=========================================================+
| RegistryHandler | attest   | 1385  | 0       | 0        |
|-----------------+----------+-------+---------+----------|
| RegistryHandler | record   | 1386  | 0       | 0        |
|-----------------+----------+-------+---------+----------|
| RegistryHandler | warp     | 1325  | 0       | 0        |
╰-----------------+----------+-------+---------+----------╯

[PASS] invariant_violatedEqualsFails() (runs: 128, calls: 4096, reverts: 0)

╭-----------------+----------+-------+---------+----------╮
| Contract        | Selector | Calls | Reverts | Discards |
+=========================================================+
| RegistryHandler | attest   | 1385  | 0       | 0        |
|-----------------+----------+-------+---------+----------|
| RegistryHandler | record   | 1386  | 0       | 0        |
|-----------------+----------+-------+---------+----------|
| RegistryHandler | warp     | 1325  | 0       | 0        |
╰-----------------+----------+-------+---------+----------╯

Suite result: ok. 3 passed; 0 failed; 0 skipped; finished in 2.10s (6.20s CPU time)

Ran 5 test suites in 2.10s (3.45s CPU time): 36 tests passed, 0 failed, 1 skipped (37 total tests)

╭------------------------------------------+------------------+------------------+-----------------+-----------------╮
| File                                     | % Lines          | % Statements     | % Branches      | % Funcs         |
+====================================================================================================================+
| src/GuardedMarketCreator.sol             | 100.00% (21/21)  | 100.00% (21/21)  | 100.00% (5/5)   | 100.00% (5/5)   |
|------------------------------------------+------------------+------------------+-----------------+-----------------|
| src/ShortweightRegistry.sol              | 100.00% (72/72)  | 100.00% (89/89)  | 100.00% (15/15) | 100.00% (14/14) |
|------------------------------------------+------------------+------------------+-----------------+-----------------|
| test/ShortweightRegistry.invariant.t.sol | 100.00% (23/23)  | 100.00% (25/25)  | 100.00% (1/1)   | 100.00% (4/4)   |
|------------------------------------------+------------------+------------------+-----------------+-----------------|
| test/checks/AssumptionChecks.sol         | 47.54% (251/528) | 46.25% (321/694) | 39.66% (46/116) | 51.72% (30/58)  |
|------------------------------------------+------------------+------------------+-----------------+-----------------|
| test/fork/ForkCheck.t.sol                | 0.00% (0/2)      | 0.00% (0/1)      | 100.00% (0/0)   | 0.00% (0/1)     |
|------------------------------------------+------------------+------------------+-----------------+-----------------|
| test/mutants/Mutants.sol                 | 100.00% (68/68)  | 98.36% (60/61)   | 88.89% (8/9)    | 100.00% (20/20) |
|------------------------------------------+------------------+------------------+-----------------+-----------------|
| Total                                    | 60.92% (435/714) | 57.91% (516/891) | 51.37% (75/146) | 71.57% (73/102) |
╰------------------------------------------+------------------+------------------+-----------------+-----------------╯
```

## Slither (`python -m slither src/ --filter-paths "lib/|test/"`)

| Severity | Count | Finding | Decision |
|---|---|---|---|
| High | 0 | | |
| Medium | 0 | | |
| Low | 3 | `missing-zero-check`: `transferOwnership` does not reject the zero address | Kept. Setting zero cancels a pending transfer; `acceptOwnership` must be called by the new owner, so the zero address can never take over. |
| | | `reentrancy-events`: `GuardedMarketCreator.createMarket` emits its event after calling Morpho | Kept. The call target is the Morpho address fixed at construction, and there is no state to re-enter. |
| | | `timestamp`: `isFresh` compares `block.timestamp` | Kept. Freshness is measured in days; second-level drift does not matter. |
| Informational | 1 | `missing-inheritance`: `GuardedMarketCreator` could inherit `IMorphoCreateMarket` | Kept. That interface describes Morpho, not this contract. |

Raw output:

```
INFO:Detectors:
Detector: missing-zero-check
ShortweightRegistry.transferOwnership(address).to (src/ShortweightRegistry.sol#109) lacks a zero-check on :
		- pendingOwner = to (src/ShortweightRegistry.sol#110)
Reference: https://github.com/crytic/slither/wiki/Detector-Documentation#missing-zero-address-validation
INFO:Detectors:
Detector: reentrancy-events
Reentrancy in GuardedMarketCreator.createMarket(MarketParams) (src/GuardedMarketCreator.sol#42-47):
	External calls:
	- morpho.createMarket(p) (src/GuardedMarketCreator.sol#44)
	Event emitted after the call(s):
	- MarketCreatedWithCheck(id,p.collateralToken,c.reportHash) (src/GuardedMarketCreator.sol#46)
Reference: https://github.com/crytic/slither/wiki/Detector-Documentation#reentrancy-vulnerabilities-4
INFO:Detectors:
Detector: timestamp
ShortweightRegistry.isFresh(address,uint256) (src/ShortweightRegistry.sol#177-183) uses timestamp for comparisons
	Dangerous comparisons:
	- block.timestamp - c.recordedAt > maxAge (src/ShortweightRegistry.sol#181)
Reference: https://github.com/crytic/slither/wiki/Detector-Documentation#block-timestamp
INFO:Detectors:
Detector: missing-inheritance
GuardedMarketCreator (src/GuardedMarketCreator.sol#23-69) should inherit from IMorphoCreateMarket (src/GuardedMarketCreator.sol#15-17)
Reference: https://github.com/crytic/slither/wiki/Detector-Documentation#missing-inheritance
INFO:Slither:src/ analyzed (3 contracts with 102 detectors), 4 result(s) found
```
