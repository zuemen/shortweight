// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {ShortweightRegistry} from "./ShortweightRegistry.sol";

/// @notice Morpho Blue 建市場用到的最小介面（參數順序照 Morpho Blue 的 MarketParams）。
struct MarketParams {
    address loanToken;
    address collateralToken;
    address oracle;
    address irm;
    uint256 lltv;
}

interface IMorphoCreateMarket {
    function createMarket(MarketParams memory marketParams) external;
}

/// @title GuardedMarketCreator
/// @notice 示範「建市場前先查、違反就不建」：擔保品代幣沒有新鮮體檢、有任何假設 FAIL、
///         或要建的 LLTV 高於體檢建議值，就拒絕呼叫 Morpho 的 createMarket。
/// @dev 只是一層前置檢查；Morpho 本身的 createMarket 規則（IRM、LLTV 白名單、市場已存在）照舊由 Morpho 判斷。
contract GuardedMarketCreator {
    IMorphoCreateMarket public immutable morpho;
    ShortweightRegistry public immutable registry;
    /// @notice 體檢最多可以多舊（秒）。
    uint256 public immutable maxAge;

    event MarketCreatedWithCheck(bytes32 indexed id, address indexed collateralToken, bytes32 reportHash);

    error NoFreshCheck(address collateralToken);
    error AssumptionsViolated(address collateralToken, uint8 violated);
    error LltvAboveSuggested(uint256 lltv, uint256 suggested);

    constructor(IMorphoCreateMarket morpho_, ShortweightRegistry registry_, uint256 maxAge_) {
        morpho = morpho_;
        registry = registry_;
        maxAge = maxAge_;
    }

    /// @notice 先查體檢，再替呼叫者建 Morpho 市場。回傳 Morpho 的市場 id。
    function createMarket(MarketParams calldata p) external returns (bytes32 id) {
        ShortweightRegistry.Check memory c = _requirePassing(p.collateralToken, p.lltv);
        morpho.createMarket(p);
        id = keccak256(abi.encode(p));
        emit MarketCreatedWithCheck(id, p.collateralToken, c.reportHash);
    }

    /// @notice 不建市場，只回答「現在建得建不得」；建不得時回傳原因（給前端或 allocator 用）。
    function canCreate(address collateralToken, uint256 lltv) external view returns (bool ok, bytes memory reason) {
        try this.check(collateralToken, lltv) {
            return (true, "");
        } catch (bytes memory r) {
            return (false, r);
        }
    }

    /// @notice 對外的檢查入口（canCreate 用 try/catch 呼叫它）。
    function check(address collateralToken, uint256 lltv) external view {
        _requirePassing(collateralToken, lltv);
    }

    function _requirePassing(address token, uint256 lltv) internal view returns (ShortweightRegistry.Check memory c) {
        if (!registry.isFresh(token, maxAge)) revert NoFreshCheck(token);
        c = registry.latestCheck(token);
        if (c.violated > 0) revert AssumptionsViolated(token, c.violated);
        if (c.maxLltv != type(uint256).max && lltv > c.maxLltv) revert LltvAboveSuggested(lltv, c.maxLltv);
    }
}
