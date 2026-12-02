// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {Test} from "forge-std/Test.sol";
import {ShortweightRegistry} from "../src/ShortweightRegistry.sol";
import {GuardedMarketCreator, MarketParams, IMorphoCreateMarket} from "../src/GuardedMarketCreator.sol";

/// @notice 假的 Morpho：只記住被要求建的市場。
contract MockMorpho is IMorphoCreateMarket {
    uint256 public created;
    MarketParams public last;

    function createMarket(MarketParams memory p) external {
        created++;
        last = p;
    }
}

contract GuardedMarketCreatorTest is Test {
    ShortweightRegistry reg;
    MockMorpho morpho;
    GuardedMarketCreator guard;
    address checker = makeAddr("checker");
    address good = makeAddr("goodToken");
    address bad = makeAddr("badToken");

    function setUp() public {
        reg = new ShortweightRegistry(address(this));
        reg.setChecker(checker, true);
        morpho = new MockMorpho();
        guard = new GuardedMarketCreator(morpho, reg, 7 days);
    }

    function _record(address token, uint256 statuses, uint256 maxLltv) internal {
        vm.prank(checker);
        reg.recordCheck(
            token,
            ShortweightRegistry.CheckInput({
                chainId: 4663,
                forkBlock: 1,
                assumptionsVersion: 1,
                assumptionsTotal: 6,
                statuses: statuses,
                roleHoldersHash: bytes32("roles"),
                reportHash: keccak256(abi.encode(token)),
                supplyCapUsdg: type(uint256).max,
                maxLltv: maxLltv,
                reportURI: ""
            })
        );
    }

    function _p(address collateral, uint256 lltv) internal pure returns (MarketParams memory) {
        return MarketParams(address(0xA), collateral, address(0xB), address(0xC), lltv);
    }

    function test_createsWhenAllPass() public {
        _record(good, 0x441111, 0.77e18); // A1–A4 PASS，A5–A6 UNKNOWN
        bytes32 id = guard.createMarket(_p(good, 0.77e18));
        assertEq(morpho.created(), 1);
        assertEq(id, keccak256(abi.encode(_p(good, 0.77e18))));
    }

    function test_warnDoesNotBlock() public {
        _record(good, 0x333111, type(uint256).max);
        guard.createMarket(_p(good, 0.945e18));
        assertEq(morpho.created(), 1);
    }

    function test_blocksWhenAnyFail() public {
        _record(bad, 0x333112, type(uint256).max); // A1 FAIL
        vm.expectRevert(abi.encodeWithSelector(GuardedMarketCreator.AssumptionsViolated.selector, bad, uint8(1)));
        guard.createMarket(_p(bad, 0.625e18));
        assertEq(morpho.created(), 0);
    }

    function test_blocksWithoutCheck() public {
        vm.expectRevert(abi.encodeWithSelector(GuardedMarketCreator.NoFreshCheck.selector, good));
        guard.createMarket(_p(good, 0.5e18));
    }

    function test_blocksWhenStale() public {
        _record(good, 0x111111, type(uint256).max);
        vm.warp(block.timestamp + 7 days + 1);
        vm.expectRevert(abi.encodeWithSelector(GuardedMarketCreator.NoFreshCheck.selector, good));
        guard.createMarket(_p(good, 0.5e18));
    }

    function test_blocksWhenRoleHoldersChanged() public {
        _record(good, 0x111111, type(uint256).max);
        vm.prank(checker);
        reg.attestRoleHolders(good, bytes32("new roles"));
        vm.expectRevert(abi.encodeWithSelector(GuardedMarketCreator.NoFreshCheck.selector, good));
        guard.createMarket(_p(good, 0.5e18));
    }

    function test_blocksLltvAboveSuggestion() public {
        _record(good, 0x111111, 0.77e18);
        vm.expectRevert(
            abi.encodeWithSelector(GuardedMarketCreator.LltvAboveSuggested.selector, 0.86e18, 0.77e18)
        );
        guard.createMarket(_p(good, 0.86e18));
    }

    function test_canCreate_reportsReason() public {
        _record(bad, 0x333112, type(uint256).max);
        (bool ok, bytes memory reason) = guard.canCreate(bad, 0.5e18);
        assertFalse(ok);
        assertEq(reason, abi.encodeWithSelector(GuardedMarketCreator.AssumptionsViolated.selector, bad, uint8(1)));
        _record(good, 0x111111, type(uint256).max);
        (ok, reason) = guard.canCreate(good, 0.5e18);
        assertTrue(ok);
        assertEq(reason.length, 0);
    }
}
