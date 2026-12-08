// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {Test} from "forge-std/Test.sol";
import {ShortweightRegistry} from "../src/ShortweightRegistry.sol";

/// @notice Unit tests for the registry.
contract ShortweightRegistryTest is Test {
    ShortweightRegistry reg;
    address owner = makeAddr("owner");
    address checker = makeAddr("checker");
    address token = makeAddr("token");

    function setUp() public {
        reg = new ShortweightRegistry(owner);
        vm.prank(owner);
        reg.setChecker(checker, true);
    }

    /// Six results: A1 FAIL, A2 A3 PASS, A4 A5 A6 WARN.
    function _statuses() internal pure returns (uint256 s) {
        uint8[6] memory v = [uint8(2), 1, 1, 3, 3, 3];
        for (uint256 i; i < 6; ++i) s |= uint256(v[i]) << (i * 4);
    }

    function _input(uint256 statuses, bytes32 roles) internal pure returns (ShortweightRegistry.CheckInput memory) {
        return ShortweightRegistry.CheckInput({
            chainId: 4663,
            forkBlock: 127_822_083,
            assumptionsVersion: 1,
            assumptionsTotal: 6,
            statuses: statuses,
            roleHoldersHash: roles,
            reportHash: keccak256("report"),
            supplyCapUsdg: 114_155e6,
            maxLltv: 0.625e18,
            reportURI: "reports/NVDA.json"
        });
    }

    function test_record_countsFailsItself() public {
        vm.prank(checker);
        uint256 i = reg.recordCheck(token, _input(_statuses(), bytes32("r1")));
        assertEq(i, 0);
        ShortweightRegistry.Check memory c = reg.latestCheck(token);
        assertEq(c.violated, 1);
        assertEq(c.forkBlock, 127_822_083);
        assertEq(c.checker, checker);
        assertEq(reg.statusOf(token, 0), reg.FAIL());
        assertEq(reg.statusOf(token, 3), reg.WARN());
        assertEq(reg.statusOf(token, 9), 0);
        assertEq(reg.checkCount(token), 1);
    }

    function test_record_emitsEvent() public {
        vm.expectEmit(true, true, true, true);
        emit ShortweightRegistry.CheckRecorded(token, 0, checker, 127_822_083, 1, keccak256("report"));
        vm.prank(checker);
        reg.recordCheck(token, _input(_statuses(), bytes32("r1")));
    }

    function test_record_onlyChecker() public {
        vm.expectRevert(ShortweightRegistry.NotChecker.selector);
        reg.recordCheck(token, _input(_statuses(), bytes32("r1")));
    }

    function test_record_rejectsZeroToken() public {
        vm.prank(checker);
        vm.expectRevert(ShortweightRegistry.ZeroAddress.selector);
        reg.recordCheck(address(0), _input(_statuses(), bytes32("r1")));
    }

    function test_record_rejectsBadStatus() public {
        uint256 s = _statuses() | (uint256(5) << 4); // result 2 becomes 1|5 = 5, which is invalid
        vm.prank(checker);
        vm.expectRevert(abi.encodeWithSelector(ShortweightRegistry.BadStatus.selector, uint8(1), uint8(5)));
        reg.recordCheck(token, _input(s, bytes32("r1")));
    }

    function test_record_rejectsZeroStatus() public {
        uint256 s = _statuses() & ~(uint256(0xF) << 8); // result 3 cleared to 0
        vm.prank(checker);
        vm.expectRevert(abi.encodeWithSelector(ShortweightRegistry.BadStatus.selector, uint8(2), uint8(0)));
        reg.recordCheck(token, _input(s, bytes32("r1")));
    }

    function test_record_rejectsStatusBeyondTotal() public {
        uint256 s = _statuses() | (uint256(1) << 24); // result 7 is set, but total is 6
        vm.prank(checker);
        vm.expectRevert(ShortweightRegistry.StatusBeyondTotal.selector);
        reg.recordCheck(token, _input(s, bytes32("r1")));
    }

    function test_record_rejectsBadTotal() public {
        ShortweightRegistry.CheckInput memory inp = _input(_statuses(), bytes32("r1"));
        inp.assumptionsTotal = 0;
        vm.prank(checker);
        vm.expectRevert(abi.encodeWithSelector(ShortweightRegistry.BadAssumptionsTotal.selector, uint8(0)));
        reg.recordCheck(token, inp);
        inp.assumptionsTotal = 65;
        vm.prank(checker);
        vm.expectRevert(abi.encodeWithSelector(ShortweightRegistry.BadAssumptionsTotal.selector, uint8(65)));
        reg.recordCheck(token, inp);
    }

    function test_record_allowsSixtyFour() public {
        uint256 s;
        for (uint256 i; i < 64; ++i) s |= uint256(2) << (i * 4);
        ShortweightRegistry.CheckInput memory inp = _input(s, bytes32("r1"));
        inp.assumptionsTotal = 64;
        vm.prank(checker);
        reg.recordCheck(token, inp);
        assertEq(reg.latestCheck(token).violated, 64);
    }

    function test_latestCheck_revertsWhenNone() public {
        vm.expectRevert(abi.encodeWithSelector(ShortweightRegistry.NoCheck.selector, token));
        reg.latestCheck(token);
    }

    function test_checkAt_outOfRange() public {
        vm.expectRevert(abi.encodeWithSelector(ShortweightRegistry.IndexOutOfRange.selector, 0, 0));
        reg.checkAt(token, 0);
    }

    function test_history_keepsOrder() public {
        vm.startPrank(checker);
        reg.recordCheck(token, _input(_statuses(), bytes32("r1")));
        ShortweightRegistry.CheckInput memory inp = _input(uint256(0x111111), bytes32("r1"));
        inp.forkBlock = 127_900_000;
        reg.recordCheck(token, inp);
        vm.stopPrank();
        assertEq(reg.checkCount(token), 2);
        assertEq(reg.checkAt(token, 0).violated, 1);
        assertEq(reg.checkAt(token, 1).violated, 0);
        assertEq(reg.latestCheck(token).forkBlock, 127_900_000);
    }

    function test_isFresh_falseWithoutCheck() public view {
        assertFalse(reg.isFresh(token, 1 days));
    }

    function test_isFresh_expires() public {
        vm.prank(checker);
        reg.recordCheck(token, _input(_statuses(), bytes32("r1")));
        assertTrue(reg.isFresh(token, 1 days));
        vm.warp(block.timestamp + 1 days);
        assertTrue(reg.isFresh(token, 1 days));
        vm.warp(block.timestamp + 1);
        assertFalse(reg.isFresh(token, 1 days));
    }

    function test_isFresh_falseAfterRoleHoldersChange() public {
        vm.startPrank(checker);
        reg.recordCheck(token, _input(_statuses(), bytes32("r1")));
        vm.expectEmit(true, false, false, true);
        emit ShortweightRegistry.RoleHoldersAttested(token, bytes32("r2"), true);
        reg.attestRoleHolders(token, bytes32("r2"));
        vm.stopPrank();
        assertFalse(reg.isFresh(token, 1 days));
    }

    function test_isFresh_sameRolesStaysFresh() public {
        vm.startPrank(checker);
        reg.recordCheck(token, _input(_statuses(), bytes32("r1")));
        reg.attestRoleHolders(token, bytes32("r1"));
        vm.stopPrank();
        assertTrue(reg.isFresh(token, 1 days));
    }

    function test_isFresh_newCheckRestoresFreshness() public {
        vm.startPrank(checker);
        reg.recordCheck(token, _input(_statuses(), bytes32("r1")));
        reg.attestRoleHolders(token, bytes32("r2"));
        assertFalse(reg.isFresh(token, 1 days));
        reg.recordCheck(token, _input(_statuses(), bytes32("r2")));
        vm.stopPrank();
        assertTrue(reg.isFresh(token, 1 days));
    }

    function test_attest_beforeAnyCheck_notChanged() public {
        vm.prank(checker);
        vm.expectEmit(true, false, false, true);
        emit ShortweightRegistry.RoleHoldersAttested(token, bytes32("r1"), false);
        reg.attestRoleHolders(token, bytes32("r1"));
        assertFalse(reg.isFresh(token, 1 days));
    }

    function test_attest_onlyChecker() public {
        vm.expectRevert(ShortweightRegistry.NotChecker.selector);
        reg.attestRoleHolders(token, bytes32("r1"));
    }

    function test_setChecker_onlyOwner_andRevoke() public {
        vm.expectRevert(ShortweightRegistry.NotOwner.selector);
        reg.setChecker(address(1), true);
        vm.prank(owner);
        vm.expectRevert(ShortweightRegistry.ZeroAddress.selector);
        reg.setChecker(address(0), true);
        vm.prank(owner);
        reg.setChecker(checker, false);
        vm.prank(checker);
        vm.expectRevert(ShortweightRegistry.NotChecker.selector);
        reg.recordCheck(token, _input(_statuses(), bytes32("r1")));
    }

    function test_constructor_rejectsZeroOwner() public {
        vm.expectRevert(ShortweightRegistry.ZeroAddress.selector);
        new ShortweightRegistry(address(0));
    }

    function test_ownership_twoStep() public {
        address next = makeAddr("next");
        vm.prank(owner);
        reg.transferOwnership(next);
        assertEq(reg.owner(), owner);
        vm.expectRevert(ShortweightRegistry.NotPendingOwner.selector);
        reg.acceptOwnership();
        vm.prank(next);
        reg.acceptOwnership();
        assertEq(reg.owner(), next);
        assertEq(reg.pendingOwner(), address(0));
    }

    /// The violated count always equals the number of packed FAIL results (fuzz).
    function testFuzz_violatedMatchesFails(uint8 total, uint256 seed) public {
        total = uint8(bound(total, 1, 64));
        uint256 s;
        uint8 fails;
        for (uint256 i; i < total; ++i) {
            uint8 v = uint8(uint256(keccak256(abi.encode(seed, i))) % 4) + 1;
            if (v == 2) ++fails;
            s |= uint256(v) << (i * 4);
        }
        ShortweightRegistry.CheckInput memory inp = _input(s, bytes32("r"));
        inp.assumptionsTotal = total;
        vm.prank(checker);
        reg.recordCheck(token, inp);
        assertEq(reg.latestCheck(token).violated, fails);
    }
}
