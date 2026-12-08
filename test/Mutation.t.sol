// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {AssumptionChecks} from "./checks/AssumptionChecks.sol";
import {
    StandardToken,
    MutantIssuerBurn,
    MutantFeeOnTransfer,
    MutantNegativeRebase,
    MutantPausable,
    MutantBlacklist,
    MutantMultiplierDown,
    MutantTransferHook,
    MutantAdminBurn
} from "./mutants/Mutants.sol";

/// @notice Mutation test: the same checks run against a standard ERC-20 and 8 variants.
///         The standard token must PASS A1-A5 (no false positives); each variant must turn its target
///         assumption into a non-PASS result (caught). Results go to out-reports/mutation.json, which the
///         first table in the README reads.
contract MutationTest is AssumptionChecks {
    address holder = address(0x40DE5);

    function _target(StandardToken tok) internal returns (Target memory t) {
        tok.mint(holder, 1_000e18);
        address[] memory priv = new address[](1);
        priv[0] = address(this); // each variant's owner is this test contract, which deploys it
        t = Target({token: address(tok), holder: holder, codeSource: address(tok), privileged: priv, amount: 10e18});
    }

    function _run(Target memory t) internal returns (Result[6] memory rs) {
        (rs[0],,) = checkA1(t);
        rs[1] = checkA2(t);
        rs[2] = checkA3(t);
        rs[3] = checkA4(t);
        rs[4] = checkA5(t);
        rs[5] = checkA6(t);
    }

    function test_baseline_noFalsePositive() public {
        Result[6] memory rs = _run(_target(new StandardToken("Standard", "STD")));
        for (uint256 i; i < 5; ++i) assertEq(rs[i].status, PASS, rs[i].id);
        assertEq(rs[5].status, UNKNOWN, "A6 has no flag on a plain ERC-20");
    }

    function test_mutants_allCaught_writeScore() public {
        StandardToken[8] memory toks = [
            StandardToken(new MutantIssuerBurn()),
            StandardToken(new MutantFeeOnTransfer()),
            StandardToken(new MutantNegativeRebase()),
            StandardToken(new MutantPausable()),
            StandardToken(new MutantBlacklist()),
            StandardToken(new MutantMultiplierDown()),
            StandardToken(new MutantTransferHook()),
            StandardToken(new MutantAdminBurn())
        ];
        // which assumption should catch each variant (0-based: A1=0 ... A5=4)
        uint8[8] memory expect = [0, 1, 0, 3, 3, 4, 2, 0];
        string memory rows;
        uint256 caught;
        for (uint256 k; k < toks.length; ++k) {
            Result[6] memory rs = _run(_target(toks[k]));
            bool hit = rs[expect[k]].status != PASS && rs[expect[k]].status != UNKNOWN;
            if (hit) caught++;
            assertTrue(hit, toks[k].name());
            rows = string.concat(
                rows,
                k > 0 ? "," : "",
                '{"mutant":"', toks[k].name(), '","expected":"', rs[expect[k]].id, '","status":"',
                statusName(rs[expect[k]].status), '","evidence":"', rs[expect[k]].evidence, '"}'
            );
        }
        string memory json = string.concat(
            '{"variants":', vm.toString(toks.length), ',"caught":', vm.toString(caught), ',"rows":[', rows, "]}"
        );
        vm.writeFile("out-reports/mutation.json", json);
        assertEq(caught, toks.length);
    }
}
