// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {Test} from "forge-std/Test.sol";
import {ShortweightRegistry} from "../src/ShortweightRegistry.sol";

/// @notice 給 invariant 測試隨機呼叫的操作：寫體檢、回報權限名單、時間前進。
contract RegistryHandler is Test {
    ShortweightRegistry public reg;
    address public token = address(0xBEEF);
    uint256 public constant MAX_AGE = 7 days;

    // 影子狀態：handler 自己記住最後一次體檢與最後一次回報的名單雜湊
    bytes32 public ghostCheckHash;
    bytes32 public ghostCurrentHash;
    bool public ghostHasCheck;
    uint8 public ghostFails;
    uint256 public ghostCheckTime;

    constructor(ShortweightRegistry r) {
        reg = r;
    }

    function record(uint8 total, uint256 seed, uint8 roleSeed) external {
        total = uint8(bound(total, 1, 64));
        uint256 s;
        uint8 fails;
        for (uint256 i; i < total; ++i) {
            uint8 v = uint8(uint256(keccak256(abi.encode(seed, i))) % 4) + 1;
            if (v == 2) ++fails;
            s |= uint256(v) << (i * 4);
        }
        bytes32 h = keccak256(abi.encode(roleSeed % 4)); // 只用 4 種名單，讓「同一份名單」常常出現
        reg.recordCheck(
            token,
            ShortweightRegistry.CheckInput({
                chainId: 4663,
                forkBlock: block.number,
                assumptionsVersion: 1,
                assumptionsTotal: total,
                statuses: s,
                roleHoldersHash: h,
                reportHash: keccak256(abi.encode(seed)),
                supplyCapUsdg: type(uint256).max,
                maxLltv: type(uint256).max,
                reportURI: ""
            })
        );
        ghostCheckHash = h;
        ghostCurrentHash = h;
        ghostHasCheck = true;
        ghostFails = fails;
        ghostCheckTime = block.timestamp;
    }

    function attest(uint8 roleSeed) external {
        bytes32 h = keccak256(abi.encode(roleSeed % 4));
        reg.attestRoleHolders(token, h);
        ghostCurrentHash = h;
    }

    function warp(uint32 dt) external {
        vm.warp(block.timestamp + bound(dt, 0, 3 days));
    }
}

/// @notice 不變量：權限名單和體檢當時不同、或體檢過期，`isFresh` 一定回 false；違反條數一定等於 FAIL 個數。
contract ShortweightRegistryInvariantTest is Test {
    ShortweightRegistry reg;
    RegistryHandler handler;

    function setUp() public {
        reg = new ShortweightRegistry(address(this));
        handler = new RegistryHandler(reg);
        reg.setChecker(address(handler), true);
        targetContract(address(handler));
    }

    function invariant_roleChangeMeansNotFresh() public view {
        bool fresh = reg.isFresh(handler.token(), handler.MAX_AGE());
        if (handler.ghostCurrentHash() != handler.ghostCheckHash()) assertFalse(fresh);
        if (!handler.ghostHasCheck()) assertFalse(fresh);
    }

    function invariant_freshMatchesDefinition() public view {
        if (!handler.ghostHasCheck()) return;
        bool expected = block.timestamp - handler.ghostCheckTime() <= handler.MAX_AGE()
            && handler.ghostCurrentHash() == handler.ghostCheckHash();
        assertEq(reg.isFresh(handler.token(), handler.MAX_AGE()), expected);
    }

    function invariant_violatedEqualsFails() public view {
        if (!handler.ghostHasCheck()) return;
        assertEq(reg.latestCheck(handler.token()).violated, handler.ghostFails());
    }
}
