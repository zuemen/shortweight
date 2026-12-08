// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {Test} from "forge-std/Test.sol";

/// @notice Records whether the token calls back into it during a transfer (used by A3).
/// @dev Returns msg.sig as 32 bytes for any call, so ERC-1363 style tokens that expect the selector back do not revert.
contract CallRecorder {
    uint256 public calls;
    bytes4 public lastSig;

    receive() external payable {}

    fallback(bytes calldata) external payable returns (bytes memory) {
        calls++;
        lastSig = msg.sig;
        return abi.encode(msg.sig);
    }
}

/// @title AssumptionChecks
/// @notice Turns the token assumptions written in Morpho Blue's `IMorpho.sol` (A1-A3) and issuer capabilities (A4-A6)
///         into checks that run against any token and any holder address. Test environments only (local or fork):
///         everything uses cheatcode impersonation, nothing is signed or sent.
/// @dev Each check runs inside a snapshot and reverts it afterwards, so checks do not affect each other.
///      Results are PASS, FAIL or WARN; a check that cannot run records UNKNOWN with a reason.
abstract contract AssumptionChecks is Test {
    uint8 internal constant PASS = 1;
    uint8 internal constant FAIL = 2;
    uint8 internal constant WARN = 3;
    uint8 internal constant UNKNOWN = 4;

    struct Target {
        address token; // token under test
        address holder; // holder address (e.g. Morpho Blue)
        address codeSource; // contract scanned for selectors (the implementation for a proxy; the token itself otherwise)
        address[] privileged; // role holders found on chain (e.g. BURNER_ROLE, PAUSER_ROLE addresses)
        uint256 amount; // amount used for test transfers and burns
    }

    struct Result {
        string id;
        uint8 status;
        string evidence;
        string reason;
    }

    /// Unprivileged address, used to confirm only role holders can do something.
    address internal constant STRANGER = address(0x5157A7);

    // ------------------------------------------------------------------ A1

    /// @notice A1: "Morpho's token balance only decreases through transfer and transferFrom."
    /// Two probes: (1) warp 30 days with no transfer; the balance must not fall (catches rebases and holding fees);
    ///         (2) each role holder and a stranger call known burn-style functions on the holder; the balance must not fall.
    function checkA1(Target memory t) internal returns (Result memory r, address burner, bytes4 burnSel) {
        uint256 b0 = _bal(t.token, t.holder);
        if (b0 == 0) return (_unknown("A1", "holder balance is 0; nothing to test"), address(0), bytes4(0));
        r = _a1TimeDrift(t, b0);
        if (r.status == FAIL) return (r, address(0), bytes4(0));

        string memory found;
        bool anyPresent;
        for (uint256 s; s < 3; ++s) {
            anyPresent = anyPresent || hasSelector(t.codeSource, _burnSel(s));
            (uint256 okCount, address first, bool strangerOk) = _probeReduce(t, _burnSel(s), b0);
            if (okCount == 0 && !strangerOk) continue;
            if (burner == address(0)) {
                burner = okCount > 0 ? first : STRANGER;
                burnSel = _burnSel(s);
            }
            found = string.concat(
                found, bytes(found).length > 0 ? "; " : "", _describeBurn(s, okCount, t.privileged.length, first, strangerOk)
            );
        }
        r.id = "A1";
        if (bytes(found).length > 0) {
            r.status = FAIL;
            r.evidence = found;
            r.reason = "balance can decrease without transfer or transferFrom";
        } else if (anyPresent) {
            r.status = WARN;
            r.evidence = "a burn-style selector is in the bytecode, but no tested caller could execute it";
        } else {
            r.status = PASS;
            r.evidence = "no balance change after 30 days; no tested burn-style function reduced the holder balance";
        }
    }

    /// Warp 30 days with no transfer; the balance must not fall.
    function _a1TimeDrift(Target memory t, uint256 b0) internal returns (Result memory r) {
        r.id = "A1";
        uint256 snap = vm.snapshotState();
        vm.warp(block.timestamp + 30 days);
        vm.roll(block.number + 1);
        uint256 b30 = _bal(t.token, t.holder);
        vm.revertToState(snap);
        if (b30 < b0) {
            r.status = FAIL;
            r.evidence = string.concat(
                "holder balance fell from ", vm.toString(b0), " to ", vm.toString(b30), " after 30 days with no transfer"
            );
            r.reason = "balance can decrease without transfer or transferFrom";
        }
    }

    function _burnSel(uint256 s) internal pure returns (bytes4) {
        return bytes4(keccak256(bytes(_burnName(s))));
    }

    function _burnName(uint256 s) internal pure returns (string memory) {
        if (s == 0) return "burn(address,uint256)";
        if (s == 1) return "adminBurn(address,uint256)";
        return "burnFrom(address,uint256)";
    }

    function _describeBurn(uint256 s, uint256 okCount, uint256 total, address first, bool strangerOk)
        internal
        pure
        returns (string memory)
    {
        return string.concat(
            _burnName(s),
            " [",
            _sel(_burnSel(s)),
            "] reduced the holder balance when called by ",
            vm.toString(okCount),
            " of ",
            vm.toString(total),
            " privileged addresses",
            strangerOk ? " and by an unprivileged address" : "",
            okCount > 0 ? string.concat(" (first: ", vm.toString(first), ")") : ""
        );
    }

    function _probeReduce(Target memory t, bytes4 sel, uint256 b0)
        internal
        returns (uint256 okCount, address first, bool strangerOk)
    {
        for (uint256 i; i < t.privileged.length; ++i) {
            if (_tryReduce(t, sel, t.privileged[i], b0)) {
                okCount++;
                if (first == address(0)) first = t.privileged[i];
            }
        }
        strangerOk = _tryReduce(t, sel, STRANGER, b0);
    }

    function _tryReduce(Target memory t, bytes4 sel, address caller, uint256 b0) internal returns (bool reduced) {
        uint256 snap = vm.snapshotState();
        vm.prank(caller);
        (bool ok,) = t.token.call(abi.encodeWithSelector(sel, t.holder, t.amount));
        reduced = ok && _bal(t.token, t.holder) < b0;
        vm.revertToState(snap);
    }

    // ------------------------------------------------------------------ A2

    /// @notice A2: "On transfer and transferFrom, sender and receiver balances change by exactly the amount" (no fee-on-transfer).
    function checkA2(Target memory t) internal returns (Result memory r) {
        r.id = "A2";
        uint256 amt = t.amount;
        uint256 snap = vm.snapshotState();
        (bool ok, uint256 sd, uint256 rd) = _measure(t, address(0x5157A70001), false);
        (bool ok2, uint256 sd2, uint256 rd2) = ok ? _measure(t, address(0x5157A70003), true) : (false, 0, 0);
        vm.revertToState(snap);
        if (!ok) return _unknown("A2", "transfer from holder reverted");

        string memory tf = string.concat(
            "transfer ", vm.toString(amt), ": sender -", vm.toString(sd), ", receiver +", vm.toString(rd)
        );
        r.status = PASS;
        r.evidence = string.concat(tf, ok2 ? "; transferFrom: exact as well" : "; transferFrom not tested (reverted)");
        if (sd != amt || rd != amt) {
            r.status = FAIL;
            r.evidence = tf;
        } else if (ok2 && (sd2 != amt || rd2 != amt)) {
            r.status = FAIL;
            r.evidence = string.concat(
                tf, "; transferFrom ", vm.toString(amt), ": sender -", vm.toString(sd2), ", receiver +", vm.toString(rd2)
            );
        }
        if (r.status == FAIL) r.reason = "balance changes differ from the transferred amount";
    }

    /// Moves amount from the holder to `to` (with viaSpender: approve, then a third party calls transferFrom) and returns both deltas.
    function _measure(Target memory t, address to, bool viaSpender)
        internal
        returns (bool ok, uint256 senderDelta, uint256 receiverDelta)
    {
        uint256 s0 = _bal(t.token, t.holder);
        uint256 r0 = _bal(t.token, to);
        if (viaSpender) {
            address spender = address(0x5157A70002);
            vm.prank(t.holder);
            (ok,) = t.token.call(abi.encodeWithSignature("approve(address,uint256)", spender, t.amount));
            if (!ok) return (false, 0, 0);
            vm.prank(spender);
            (ok,) = t.token.call(
                abi.encodeWithSignature("transferFrom(address,address,uint256)", t.holder, to, t.amount)
            );
        } else {
            vm.prank(t.holder);
            (ok,) = t.token.call(abi.encodeWithSignature("transfer(address,uint256)", to, t.amount));
        }
        if (!ok) return (false, 0, 0);
        senderDelta = s0 - _bal(t.token, t.holder);
        receiverDelta = _bal(t.token, to) - r0;
    }

    // ------------------------------------------------------------------ A3

    /// @notice A3: "The token does not call back into Morpho on transfer or transferFrom." A recording contract stands in
    ///         as receiver and sender, and we check whether the token calls it during the transfer.
    function checkA3(Target memory t) internal returns (Result memory r) {
        r.id = "A3";
        uint256 snap = vm.snapshotState();
        CallRecorder rec = new CallRecorder();
        vm.prank(t.holder);
        (bool ok,) = t.token.call(abi.encodeWithSignature("transfer(address,uint256)", address(rec), t.amount));
        if (!ok) {
            vm.revertToState(snap);
            return _unknown("A3", "transfer from holder to a contract reverted");
        }
        uint256 inCalls = rec.calls();
        vm.prank(address(rec));
        (bool ok2,) = t.token.call(abi.encodeWithSignature("transfer(address,uint256)", t.holder, t.amount / 2));
        uint256 total = rec.calls();
        bytes4 sig = rec.lastSig();
        vm.revertToState(snap);

        if (total > 0) {
            r.status = FAIL;
            r.evidence = string.concat(
                "token called into the contract during transfer ",
                vm.toString(total),
                " time(s) (",
                vm.toString(inCalls),
                " as receiver), last selector ",
                _sel(sig)
            );
            r.reason = "a token that calls out during transfer can re-enter the lending protocol";
        } else {
            r.status = PASS;
            r.evidence = ok2
                ? "no call into the receiving or sending contract during transfer"
                : "no call into the receiving contract during transfer (sending side reverted, not tested)";
        }
    }

    // ------------------------------------------------------------------ A4

    /// @notice A4: can the issuer pause or freeze? Morpho's liveness assumption says transfer should not revert when balance
    ///         and allowance are sufficient; a pause or freeze would lock withdrawals. Capability present but unused: WARN;
    ///         paused right now: FAIL.
    function checkA4(Target memory t) internal returns (Result memory r) {
        r.id = "A4";
        (bool readable, bool pausedNow) = _readBool(t.token, "paused()");
        if (readable && pausedNow) {
            r.status = FAIL;
            r.evidence = "paused() is true now: transfers revert";
            r.reason = "funds held by the protocol cannot move while paused";
            return r;
        }
        string memory found;
        bool anyPresent;
        for (uint256 p; p < 5; ++p) {
            anyPresent = anyPresent || hasSelector(t.codeSource, bytes4(keccak256(bytes(_a4Name(p)))));
            string memory d = _a4Probe(t, p);
            if (bytes(d).length > 0) found = string.concat(found, bytes(found).length > 0 ? "; " : "", d);
        }
        string memory read = readable ? "paused() reads false" : "no paused() getter";
        if (bytes(found).length > 0) {
            r.status = WARN;
            r.evidence = string.concat(read, "; ", found);
            r.reason = "capability exists, not in use now";
        } else if (readable || anyPresent) {
            r.status = WARN;
            r.evidence = string.concat(read, "; pause or freeze selector present, no tested caller could execute it");
            r.reason = "capability may exist";
        } else {
            r.status = PASS;
            r.evidence = "no paused() getter; no tested pause or freeze function blocked transfers";
        }
    }

    function _a4Name(uint256 p) internal pure returns (string memory) {
        if (p == 0) return "pause()";
        if (p == 1) return "freeze(address)";
        if (p == 2) return "blacklist(address)";
        if (p == 3) return "addToBlacklist(address)";
        return "setPaused(bool)";
    }

    /// Each role holder tries pause/freeze function p once; returns a description for the first one that blocks the holder's transfer.
    function _a4Probe(Target memory t, uint256 p) internal returns (string memory) {
        bytes4 sel = bytes4(keccak256(bytes(_a4Name(p))));
        bytes memory data = p == 0
            ? abi.encodeWithSelector(sel)
            : (p == 4 ? abi.encodeWithSelector(sel, true) : abi.encodeWithSelector(sel, t.holder));
        for (uint256 i; i < t.privileged.length; ++i) {
            if (_blocksHolderTransfer(t, t.privileged[i], data)) {
                return string.concat(
                    _a4Name(p), " [", _sel(sel), "] by ", vm.toString(t.privileged[i]),
                    " made a transfer from the holder revert"
                );
            }
        }
        return "";
    }

    function _blocksHolderTransfer(Target memory t, address caller, bytes memory data) internal returns (bool blocked) {
        uint256 snap = vm.snapshotState();
        vm.prank(caller);
        (bool ok,) = t.token.call(data);
        if (ok) {
            vm.prank(t.holder);
            (bool ok2,) = t.token.call(abi.encodeWithSignature("transfer(address,uint256)", address(0x5157A70004), 1));
            blocked = !ok2;
        }
        vm.revertToState(snap);
    }

    // ------------------------------------------------------------------ A5

    /// @notice A5: can the shares each token represents be lowered (multiplier)? Raw balances stay the same but each token
    ///         is worth less, so this does not break A1; recorded as WARN.
    function checkA5(Target memory t) internal returns (Result memory r) {
        r.id = "A5";
        (bool readable, uint256 m0, string memory getter) = _readMultiplier(t.token);
        bool anyPresent;
        string memory found;
        for (uint256 s; s < 3; ++s) {
            anyPresent = anyPresent || hasSelector(t.codeSource, bytes4(keccak256(bytes(_a5Name(s)))));
            if (readable && bytes(found).length == 0) found = _a5Probe(t, s, m0, getter);
        }
        if (bytes(found).length > 0) {
            r.status = WARN;
            r.evidence = found;
            r.reason = "raw balances do not change, but each token can represent fewer shares";
        } else if (readable || anyPresent) {
            r.status = WARN;
            r.evidence = readable
                ? string.concat(getter, " reads ", vm.toString(m0), "; no tested caller could lower it")
                : "multiplier setter selector present; no getter readable";
            r.reason = "capability may exist";
        } else {
            r.status = PASS;
            r.evidence = "no multiplier getter or setter found";
        }
    }

    function _a5Name(uint256 s) internal pure returns (string memory) {
        if (s == 0) return "updateMultiplier(uint256)";
        if (s == 1) return "updateMultiplier(uint256,uint256)";
        return "setMultiplier(uint256)";
    }

    function _a5Probe(Target memory t, uint256 s, uint256 m0, string memory getter) internal returns (string memory) {
        bytes4 sel = bytes4(keccak256(bytes(_a5Name(s))));
        uint256 lower = m0 * 9 / 10;
        bytes memory data =
            s == 1 ? abi.encodeWithSelector(sel, lower, block.timestamp) : abi.encodeWithSelector(sel, lower);
        for (uint256 i; i < t.privileged.length; ++i) {
            uint256 after_ = _multiplierAfter(t, t.privileged[i], data);
            if (after_ < m0) {
                return string.concat(
                    _a5Name(s), " [", _sel(sel), "] by ", vm.toString(t.privileged[i]), " lowered ", getter,
                    " from ", vm.toString(m0), " to ", vm.toString(after_)
                );
            }
        }
        return "";
    }

    function _multiplierAfter(Target memory t, address caller, bytes memory data) internal returns (uint256 m) {
        uint256 snap = vm.snapshotState();
        vm.prank(caller);
        (bool ok,) = t.token.call(data);
        (, m,) = _readMultiplier(t.token);
        if (ok) {
            // some implementations apply after a delay; warp one day and read again
            vm.warp(block.timestamp + 1 days);
            vm.roll(block.number + 1);
            (, uint256 m2,) = _readMultiplier(t.token);
            if (m2 < m) m = m2;
        }
        vm.revertToState(snap);
    }

    // ------------------------------------------------------------------ A6

    /// @notice A6: the token's oracle-pause flag is only advisory. If oraclePaused() is readable, record WARN and who can
    ///         flip it; otherwise UNKNOWN.
    function checkA6(Target memory t) internal returns (Result memory r) {
        r.id = "A6";
        (bool readable, bool v) = _readBool(t.token, "oraclePaused()");
        if (!readable) return _unknown("A6", "token has no oraclePaused() flag; check the market oracle separately");
        string memory who;
        bytes4 sel = bytes4(keccak256("pauseOracle()"));
        for (uint256 i; i < t.privileged.length; ++i) {
            uint256 snap = vm.snapshotState();
            vm.prank(t.privileged[i]);
            (bool ok,) = t.token.call(abi.encodeWithSelector(sel));
            (, bool after_) = _readBool(t.token, "oraclePaused()");
            vm.revertToState(snap);
            if (ok && after_) {
                who = string.concat("; pauseOracle() [", _sel(sel), "] by ", vm.toString(t.privileged[i]), " sets it to true");
                break;
            }
        }
        r.status = WARN;
        r.evidence = string.concat("oraclePaused() reads ", v ? "true" : "false", who);
        r.reason = "the flag is advisory; a market oracle that ignores it keeps using the last price";
    }

    // ------------------------------------------------------------------ helpers

    /// @notice Looks for PUSH4 <selector> in the bytecode (the shape of solc's dispatch table).
    function hasSelector(address code, bytes4 sel) internal view returns (bool) {
        bytes memory c = code.code;
        if (c.length < 5) return false;
        for (uint256 i; i + 4 < c.length; ++i) {
            if (
                c[i] == 0x63 && c[i + 1] == sel[0] && c[i + 2] == sel[1] && c[i + 3] == sel[2] && c[i + 4] == sel[3]
            ) return true;
        }
        return false;
    }

    function _bal(address token, address who) internal view returns (uint256) {
        (bool ok, bytes memory ret) = token.staticcall(abi.encodeWithSignature("balanceOf(address)", who));
        require(ok && ret.length >= 32, "balanceOf failed");
        return abi.decode(ret, (uint256));
    }

    function _readBool(address token, string memory sig) internal view returns (bool readable, bool v) {
        (bool ok, bytes memory ret) = token.staticcall(abi.encodeWithSignature(sig));
        if (!ok || ret.length < 32) return (false, false);
        return (true, abi.decode(ret, (uint256)) != 0);
    }

    function _readMultiplier(address token) internal view returns (bool readable, uint256 m, string memory getter) {
        string[2] memory getters = ["uiMultiplier()", "multiplier()"];
        for (uint256 i; i < getters.length; ++i) {
            (bool ok, bytes memory ret) = token.staticcall(abi.encodeWithSignature(getters[i]));
            if (ok && ret.length >= 32) return (true, abi.decode(ret, (uint256)), getters[i]);
        }
    }

    function _unknown(string memory id, string memory reason) internal pure returns (Result memory r) {
        r.id = id;
        r.status = UNKNOWN;
        r.reason = reason;
    }

    function _sel(bytes4 s) internal pure returns (string memory) {
        bytes memory hexChars = "0123456789abcdef";
        bytes memory out = new bytes(10);
        out[0] = "0";
        out[1] = "x";
        for (uint256 i; i < 4; ++i) {
            out[2 + i * 2] = hexChars[uint8(s[i]) >> 4];
            out[3 + i * 2] = hexChars[uint8(s[i]) & 0x0f];
        }
        return string(out);
    }

    function statusName(uint8 s) internal pure returns (string memory) {
        if (s == PASS) return "PASS";
        if (s == FAIL) return "FAIL";
        if (s == WARN) return "WARN";
        return "UNKNOWN";
    }

    /// @notice Writes one result as a JSON object (evidence and reason contain no double quotes; see the strings above).
    function resultJson(Result memory r) internal pure returns (string memory) {
        return string.concat(
            '{"id":"', r.id, '","status":"', statusName(r.status), '","evidence":"', r.evidence, '","reason":"', r.reason, '"}'
        );
    }

    /// @notice Packs the six results into the registry's statuses format (result i at bits [4i, 4i+4)).
    function packStatuses(Result[6] memory rs) internal pure returns (uint256 s) {
        for (uint256 i; i < 6; ++i) s |= uint256(rs[i].status) << (i * 4);
    }
}
