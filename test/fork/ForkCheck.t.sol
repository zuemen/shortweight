// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {AssumptionChecks} from "../checks/AssumptionChecks.sol";
import {ShortweightRegistry} from "../../src/ShortweightRegistry.sol";
import {GuardedMarketCreator, MarketParams, IMorphoCreateMarket} from "../../src/GuardedMarketCreator.sol";

interface IMorphoBlue {
    function idToMarketParams(bytes32 id) external view returns (address, address, address, address, uint256);
    function position(bytes32 id, address user) external view returns (uint256, uint128, uint128);
    function market(bytes32 id) external view returns (uint128, uint128, uint128, uint128, uint128, uint128);
    function isLltvEnabled(uint256 lltv) external view returns (bool);
    function repay(MarketParams memory p, uint256 assets, uint256 shares, address onBehalf, bytes memory data)
        external
        returns (uint256, uint256);
    function withdrawCollateral(MarketParams memory p, uint256 assets, address onBehalf, address receiver) external;
}

interface IOracle {
    function price() external view returns (uint256);
}

interface IAccessRegistry {
    function hasRole(bytes32 role, address account) external view returns (bool);
}

interface IERC20Min {
    function balanceOf(address) external view returns (uint256);
    function approve(address, uint256) external returns (bool);
    function transfer(address, uint256) external returns (bool);
}

/// @notice 對「一檔代幣、一個分叉區塊」跑完整體檢：A1～A6、擠兌重播（F2）、F3 的鏈上輸入、F8 建市場前置檢查示範。
/// @dev 只在設了 SW_CONFIG 環境變數、而且連到 chain 4663 的分叉時執行，否則跳過。
///      全部在 forge 的記憶體分叉裡做（冒充＝vm.prank），不簽、不送任何真實交易。
///      結果寫到 out-reports/<代號>-<區塊>.raw.json，再由 tools/build_report.py 算 F3、產生網頁讀的報告 JSON。
contract ForkCheckTest is AssumptionChecks {
    struct Pos {
        bytes32 market;
        address user;
        uint256 collateral;
        uint256 borrowShares;
    }

    struct Cfg {
        string symbol;
        address token;
        address holder;
        address codeSource;
        address accessRegistry;
        address[] privileged;
        string[] privilegedRoles;
        bytes32[] privilegedRoleHashes;
        bytes32[] positionMarkets;
        address[] positionUsers;
        uint256[] lltvCandidates;
        address whale;
    }

    struct Replay {
        uint256 bps;
        uint256 ledger;
        uint256 balanceBefore;
        uint256 burned;
        uint256 balanceAfterBurn;
        uint256 total;
        uint256 stuck;
        uint256 stuckAmount;
        uint256 balanceLeft;
        uint256 largestStuck;
        bytes32 largestStuckMarket;
        string positionsJson;
        string stuckMarketsJson;
    }

    IMorphoBlue internal morpho;
    Cfg internal cfg;

    function test_fork_check() public {
        string memory path = vm.envOr("SW_CONFIG", string(""));
        if (bytes(path).length == 0 || block.chainid != 4663) {
            vm.skip(true);
            return;
        }
        _load(path);
        morpho = IMorphoBlue(cfg.holder);

        (string memory resultsJson, Result[6] memory rs, address burner, bytes4 burnSel) = _runChecks();
        (bytes32 rolesHash, string memory rolesJson) = _roles();
        (string memory replays, string memory stuckMarkets) = _replays(burner, burnSel);

        string memory json = string.concat(
            _header(),
            ',"results":', resultsJson,
            ',"statusesPacked":"', vm.toString(packStatuses(rs)), '"',
            ',"burner":"', vm.toString(burner), '","burnSelector":"', _sel(burnSel), '"'
        );
        json = string.concat(
            json,
            ',"roleHoldersHash":"', vm.toString(rolesHash), '","roles":', rolesJson,
            ',"replays":[', replays, "]",
            ',"f3":', _f3Inputs(stuckMarkets), ',"guardDemo":', _guardDemo(rs, rolesHash), "}"
        );
        vm.writeFile(string.concat("out-reports/", cfg.symbol, "-", vm.toString(block.number), ".raw.json"), json);
    }

    /// An address can hold several roles; each address is tried once as a caller.
    function _uniqueAddresses(address[] memory xs) internal pure returns (address[] memory out) {
        out = new address[](xs.length);
        uint256 n;
        for (uint256 i; i < xs.length; ++i) {
            bool seen;
            for (uint256 j; j < n; ++j) {
                if (out[j] == xs[i]) {
                    seen = true;
                    break;
                }
            }
            if (!seen) out[n++] = xs[i];
        }
        assembly {
            mstore(out, n)
        }
    }

    function _runChecks()
        internal
        returns (string memory json, Result[6] memory rs, address burner, bytes4 burnSel)
    {
        uint256 bal = IERC20Min(cfg.token).balanceOf(cfg.holder);
        Target memory t = Target({
            token: cfg.token,
            holder: cfg.holder,
            codeSource: cfg.codeSource,
            privileged: _uniqueAddresses(cfg.privileged),
            amount: bal / 1000 == 0 ? 1 : bal / 1000
        });
        (rs[0], burner, burnSel) = checkA1(t);
        rs[1] = checkA2(t);
        rs[2] = checkA3(t);
        rs[3] = checkA4(t);
        rs[4] = checkA5(t);
        rs[5] = checkA6(t);
        json = string.concat(
            "[", resultJson(rs[0]), ",", resultJson(rs[1]), ",", resultJson(rs[2]), ",", resultJson(rs[3]), ",",
            resultJson(rs[4]), ",", resultJson(rs[5]), "]"
        );
    }

    function _header() internal view returns (string memory) {
        return string.concat(
            '{"symbol":"', cfg.symbol, '","token":"', vm.toString(cfg.token), '","chainId":', vm.toString(block.chainid),
            ',"forkBlock":', vm.toString(block.number), ',"forkTimestamp":', vm.toString(block.timestamp),
            ',"holder":"', vm.toString(cfg.holder), '","holderBalance":"',
            vm.toString(IERC20Min(cfg.token).balanceOf(cfg.holder)), '","positionsWithCollateral":', _positionCount()
        );
    }

    function _positionCount() internal view returns (string memory) {
        (, uint256 n) = _positions();
        return vm.toString(n);
    }

    /// Replays a burn of 0.1%, 1%, 5% and 10%. If SW_BURN_BPS (1-9999) is set and is not one of those, it is
    /// replayed once more and appended last. Returns the replay JSON and the markets holding stuck positions
    /// for F3: from the SW_BURN_BPS replay when the variable is set, otherwise from the 5% replay.
    function _replays(address burner, bytes4 burnSel)
        internal
        returns (string memory replays, string memory stuckMarkets)
    {
        stuckMarkets = "[]";
        uint256 extra = vm.envOr("SW_BURN_BPS", uint256(0));
        require(extra < 10_000, "SW_BURN_BPS must be 1-9999");
        if (burner == address(0)) return ("", stuckMarkets);
        uint256 f3Bps = extra == 0 ? 500 : extra;
        uint256[4] memory bpsList = [uint256(10), 100, 500, 1000];
        bool listed;
        for (uint256 i; i < bpsList.length; ++i) {
            Replay memory rp = _replay(burner, burnSel, bpsList[i]);
            replays = string.concat(replays, i > 0 ? "," : "", _replayJson(rp));
            if (bpsList[i] == f3Bps) stuckMarkets = rp.stuckMarketsJson;
            if (bpsList[i] == extra) listed = true;
        }
        if (extra != 0 && !listed) {
            Replay memory rp = _replay(burner, burnSel, extra);
            replays = string.concat(replays, ",", _replayJson(rp));
            stuckMarkets = rp.stuckMarketsJson;
        }
    }

    // ------------------------------------------------------------------ 設定

    function _load(string memory path) internal {
        string memory j = vm.readFile(path);
        cfg.symbol = vm.parseJsonString(j, ".symbol");
        cfg.token = vm.parseJsonAddress(j, ".token");
        cfg.holder = vm.parseJsonAddress(j, ".holder");
        cfg.codeSource = vm.parseJsonAddress(j, ".codeSource");
        cfg.accessRegistry = vm.parseJsonAddress(j, ".accessRegistry");
        cfg.privileged = vm.parseJsonAddressArray(j, ".privileged");
        cfg.privilegedRoles = vm.parseJsonStringArray(j, ".privilegedRoles");
        cfg.privilegedRoleHashes = vm.parseJsonBytes32Array(j, ".privilegedRoleHashes");
        cfg.positionMarkets = vm.parseJsonBytes32Array(j, ".positionMarkets");
        cfg.positionUsers = vm.parseJsonAddressArray(j, ".positionUsers");
        cfg.lltvCandidates = vm.parseJsonUintArray(j, ".lltvCandidates");
        cfg.whale = vm.parseJsonAddress(j, ".usdgWhale");
    }

    // ------------------------------------------------------------------ 權限名單

    /// 在分叉上用 hasRole 逐一確認設定檔裡的持有者「現在」還有角色，把仍有的 (角色, 地址) 依序雜湊。
    function _roles() internal view returns (bytes32 h, string memory json) {
        bytes memory packed;
        json = "[";
        uint256 n;
        for (uint256 i; i < cfg.privileged.length; ++i) {
            bool has = cfg.accessRegistry != address(0)
                && IAccessRegistry(cfg.accessRegistry).hasRole(cfg.privilegedRoleHashes[i], cfg.privileged[i]);
            if (has) packed = abi.encodePacked(packed, cfg.privilegedRoleHashes[i], cfg.privileged[i]);
            json = string.concat(
                json, n++ > 0 ? "," : "", '{"role":"', cfg.privilegedRoles[i], '","holder":"',
                vm.toString(cfg.privileged[i]), '","hasRoleNow":', has ? "true" : "false", "}"
            );
        }
        json = string.concat(json, "]");
        h = keccak256(packed);
    }

    // ------------------------------------------------------------------ F2 擠兌重播

    function _positions() internal view returns (Pos[] memory ps, uint256 n) {
        ps = new Pos[](cfg.positionUsers.length);
        for (uint256 i; i < cfg.positionUsers.length; ++i) {
            (, uint128 bs, uint128 c) = morpho.position(cfg.positionMarkets[i], cfg.positionUsers[i]);
            if (c == 0) continue;
            bool dup;
            for (uint256 k; k < n; ++k) {
                if (ps[k].market == cfg.positionMarkets[i] && ps[k].user == cfg.positionUsers[i]) dup = true;
            }
            if (dup) continue;
            ps[n++] = Pos(cfg.positionMarkets[i], cfg.positionUsers[i], c, bs);
        }
        // 小部位先領（照網頁設計規範：小部位在前、最大部位最後）
        for (uint256 i = 1; i < n; ++i) {
            Pos memory key = ps[i];
            uint256 j = i;
            while (j > 0 && ps[j - 1].collateral > key.collateral) {
                ps[j] = ps[j - 1];
                --j;
            }
            ps[j] = key;
        }
    }

    function _params(bytes32 id) internal view returns (MarketParams memory p) {
        (p.loanToken, p.collateralToken, p.oracle, p.irm, p.lltv) = morpho.idToMarketParams(id);
    }

    function _replay(address burner, bytes4 burnSel, uint256 bps) internal returns (Replay memory rp) {
        uint256 snap = vm.snapshotState();
        (Pos[] memory ps, uint256 n) = _positions();
        rp.bps = bps;
        rp.total = n;
        for (uint256 i; i < n; ++i) rp.ledger += ps[i].collateral;
        rp.balanceBefore = IERC20Min(cfg.token).balanceOf(cfg.holder);
        rp.burned = rp.balanceBefore * bps / 10_000;
        vm.prank(burner);
        (bool ok,) = cfg.token.call(abi.encodeWithSelector(burnSel, cfg.holder, rp.burned));
        require(ok, "burn failed on fork");
        rp.balanceAfterBurn = IERC20Min(cfg.token).balanceOf(cfg.holder);

        rp.positionsJson = "[";
        rp.stuckMarketsJson = "[";
        for (uint256 i; i < n; ++i) {
            bool got = _withdraw(ps[i]);
            if (!got) {
                rp.stuckMarketsJson = string.concat(
                    rp.stuckMarketsJson, rp.stuck > 0 ? "," : "", '"', vm.toString(ps[i].market), '"'
                );
                rp.stuck++;
                rp.stuckAmount += ps[i].collateral;
                if (ps[i].collateral > rp.largestStuck) {
                    rp.largestStuck = ps[i].collateral;
                    rp.largestStuckMarket = ps[i].market;
                }
            }
            rp.positionsJson = string.concat(
                rp.positionsJson, i > 0 ? "," : "", '{"collateral":"', vm.toString(ps[i].collateral), '","borrowed":',
                ps[i].borrowShares > 0 ? "true" : "false", ',"withdrawn":', got ? "true" : "false", "}"
            );
        }
        rp.positionsJson = string.concat(rp.positionsJson, "]");
        rp.stuckMarketsJson = string.concat(rp.stuckMarketsJson, "]");
        rp.balanceLeft = IERC20Min(cfg.token).balanceOf(cfg.holder);
        vm.revertToState(snap);
    }

    /// 有借款就先由別人代還（Morpho repay 允許 onBehalf），再以借款人身分全額提領擔保品。
    function _withdraw(Pos memory p) internal returns (bool ok) {
        MarketParams memory mp = _params(p.market);
        if (p.borrowShares > 0) {
            address payer = address(0x5157A7FEED);
            (,, uint128 tba, uint128 tbs,,) = morpho.market(p.market);
            uint256 need = p.borrowShares * uint256(tba) / (tbs == 0 ? 1 : tbs) * 101 / 100 + 10;
            _fund(mp.loanToken, payer, need);
            vm.prank(payer);
            IERC20Min(mp.loanToken).approve(address(morpho), type(uint256).max);
            vm.prank(payer);
            (bool rok,) = address(morpho).call(
                abi.encodeCall(IMorphoBlue.repay, (mp, 0, p.borrowShares, p.user, ""))
            );
            if (!rok) return false;
        }
        vm.prank(p.user);
        (ok,) = address(morpho).call(abi.encodeCall(IMorphoBlue.withdrawCollateral, (mp, p.collateral, p.user, p.user)));
    }

    /// 本機分叉裡給還款人資金：先試 forge-std deal；不行就從大戶轉（只發生在記憶體分叉）。
    function _fund(address token, address to, uint256 amt) internal {
        try this.dealExternal(token, to, amt) {
            if (IERC20Min(token).balanceOf(to) >= amt) return;
        } catch {}
        vm.prank(cfg.whale);
        IERC20Min(token).transfer(to, amt);
    }

    function dealExternal(address token, address to, uint256 amt) external {
        deal(token, to, amt);
    }

    function _replayJson(Replay memory rp) internal pure returns (string memory) {
        return string.concat(
            '{"burnBps":', vm.toString(rp.bps), ',"ledger":"', vm.toString(rp.ledger), '","balanceBefore":"',
            vm.toString(rp.balanceBefore), '","burned":"', vm.toString(rp.burned), '","balanceAfterBurn":"',
            vm.toString(rp.balanceAfterBurn), '","positionsTotal":', vm.toString(rp.total), ',"positionsStuck":',
            vm.toString(rp.stuck), ',"stuckAmount":"', vm.toString(rp.stuckAmount), '","balanceLeft":"',
            vm.toString(rp.balanceLeft), '","largestStuck":"', vm.toString(rp.largestStuck), '","largestStuckMarket":"',
            vm.toString(rp.largestStuckMarket), '","stuckMarkets":', rp.stuckMarketsJson, ',"positions":',
            rp.positionsJson, "}"
        );
    }

    // ------------------------------------------------------------------ F3 鏈上輸入

    /// 讀 F3 要的鏈上值：已啟用 LLTV、卡住部位所在市場的存借款、最大卡住部位所在市場的 LLTV 與預言機價格。
    function _f3Inputs(string memory stuckMarketsJson) internal view returns (string memory json) {
        json = '{"lltvEnabled":[';
        uint256 k;
        for (uint256 i; i < cfg.lltvCandidates.length; ++i) {
            if (!morpho.isLltvEnabled(cfg.lltvCandidates[i])) continue;
            json = string.concat(json, k++ > 0 ? "," : "", '"', vm.toString(cfg.lltvCandidates[i]), '"');
        }
        json = string.concat(json, '],"markets":[');
        bytes32[] memory ids = vm.parseJsonBytes32Array(string.concat('{"a":', stuckMarketsJson, "}"), ".a");
        uint256 written;
        for (uint256 i; i < ids.length; ++i) {
            bool seen;
            for (uint256 j; j < i; ++j) if (ids[j] == ids[i]) seen = true;
            if (seen) continue;
            json = string.concat(json, written++ > 0 ? "," : "", _marketJson(ids[i]));
        }
        json = string.concat(json, "]}");
    }

    function _marketJson(bytes32 id) internal view returns (string memory) {
        MarketParams memory p = _params(id);
        (uint128 tsa,, uint128 tba,,,) = morpho.market(id);
        (bool ok, bytes memory ret) = p.oracle.staticcall(abi.encodeCall(IOracle.price, ()));
        string memory price = ok && ret.length >= 32 ? vm.toString(abi.decode(ret, (uint256))) : "";
        (bool dok, bytes memory dret) = p.loanToken.staticcall(abi.encodeWithSignature("decimals()"));
        return string.concat(
            '{"id":"', vm.toString(id), '","loanToken":"', vm.toString(p.loanToken), '","loanDecimals":',
            dok ? vm.toString(abi.decode(dret, (uint256))) : "null", ',"oracle":"', vm.toString(p.oracle),
            '","oraclePrice":"', price, '","lltv":"', vm.toString(p.lltv), '","totalSupplyAssets":"',
            vm.toString(uint256(tsa)), '","totalBorrowAssets":"', vm.toString(uint256(tba)), '"}'
        );
    }

    // ------------------------------------------------------------------ F8 建市場前置檢查示範

    /// 在分叉上部署登錄合約與 GuardedMarketCreator，寫入這次的體檢結果，再試著替這檔代幣建一個新市場。
    function _guardDemo(Result[6] memory rs, bytes32 rolesHash) internal returns (string memory) {
        uint256 snap = vm.snapshotState();
        ShortweightRegistry reg = new ShortweightRegistry(address(this));
        reg.setChecker(address(this), true);
        reg.recordCheck(
            cfg.token,
            ShortweightRegistry.CheckInput({
                chainId: block.chainid,
                forkBlock: block.number,
                assumptionsVersion: 1,
                assumptionsTotal: 6,
                statuses: packStatuses(rs),
                roleHoldersHash: rolesHash,
                reportHash: bytes32(0),
                supplyCapUsdg: type(uint256).max,
                maxLltv: type(uint256).max,
                reportURI: ""
            })
        );
        GuardedMarketCreator guard = new GuardedMarketCreator(IMorphoCreateMarket(address(morpho)), reg, 7 days, 3);
        // 借用第一個既有市場的借出幣與利率模型，換一個新的預言機地址，確保是「新市場」
        MarketParams memory p = _params(cfg.positionMarkets.length > 0 ? cfg.positionMarkets[0] : bytes32(0));
        p.oracle = address(new FixedOracle());
        p.lltv = 0.385e18;
        (bool ok, bytes memory reason) = address(guard).call(abi.encodeCall(GuardedMarketCreator.createMarket, (p)));
        vm.revertToState(snap);
        string memory why = ok ? "created" : _decodeGuardError(reason);
        return string.concat('{"lltvTried":"', vm.toString(p.lltv), '","created":', ok ? "true" : "false", ',"result":"', why, '"}');
    }

    function _decodeGuardError(bytes memory r) internal pure returns (string memory) {
        if (r.length < 4) return "reverted without reason";
        bytes4 s = bytes4(r);
        if (s == GuardedMarketCreator.AssumptionsViolated.selector) return "AssumptionsViolated";
        if (s == GuardedMarketCreator.NoFreshCheck.selector) return "NoFreshCheck";
        if (s == GuardedMarketCreator.LltvAboveSuggested.selector) return "LltvAboveSuggested";
        if (s == GuardedMarketCreator.TooFewAssumptions.selector) return "TooFewAssumptions";
        if (s == GuardedMarketCreator.AssumptionUnknown.selector) return "AssumptionUnknown";
        return string.concat("reverted ", vm.toString(r));
    }
}

/// 示範用預言機：只為了讓新市場的參數組合是全新的。
contract FixedOracle {
    function price() external pure returns (uint256) {
        return 1e36;
    }
}
