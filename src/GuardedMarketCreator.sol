// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {ShortweightRegistry} from "./ShortweightRegistry.sol";

/// @notice Minimal Morpho Blue interface for market creation (field order follows Morpho Blue's MarketParams).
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
/// @notice Checks the registry before creating a market and refuses when the check does not pass: the collateral
///         token has no fresh check, any assumption FAILs, one of the first `requiredKnown` assumptions is UNKNOWN,
///         or the requested LLTV is above the suggested maximum.
/// @dev Only a pre-check. Morpho's own createMarket rules (IRM and LLTV allowlists, market already exists) still apply.
contract GuardedMarketCreator {
    IMorphoCreateMarket public immutable morpho;
    ShortweightRegistry public immutable registry;
    /// @notice Maximum age of a check, in seconds.
    uint256 public immutable maxAge;
    /// @notice The first `requiredKnown` assumptions (counting from A1) must not be UNKNOWN.
    ///         0 disables this rule.
    uint8 public immutable requiredKnown;

    /// @dev Same values as ShortweightRegistry.UNKNOWN and ShortweightRegistry.UNKNOWN_VALUE.
    uint8 internal constant STATUS_UNKNOWN = 4;
    uint256 internal constant UNKNOWN_VALUE = type(uint256).max;

    event MarketCreatedWithCheck(bytes32 indexed id, address indexed collateralToken, bytes32 reportHash);

    error NoFreshCheck(address collateralToken);
    error AssumptionsViolated(address collateralToken, uint8 violated);
    error TooFewAssumptions(address collateralToken, uint8 total, uint8 required);
    /// @param index 0-based (0 = A1).
    error AssumptionUnknown(address collateralToken, uint8 index);
    error LltvAboveSuggested(uint256 lltv, uint256 suggested);

    constructor(IMorphoCreateMarket morpho_, ShortweightRegistry registry_, uint256 maxAge_, uint8 requiredKnown_) {
        morpho = morpho_;
        registry = registry_;
        maxAge = maxAge_;
        requiredKnown = requiredKnown_;
    }

    /// @notice Checks the registry, then creates the Morpho market for the caller. Returns Morpho's market id.
    function createMarket(MarketParams calldata p) external returns (bytes32 id) {
        ShortweightRegistry.Check memory c = _requirePassing(p.collateralToken, p.lltv);
        morpho.createMarket(p);
        id = keccak256(abi.encode(p));
        emit MarketCreatedWithCheck(id, p.collateralToken, c.reportHash);
    }

    /// @notice Answers whether a market could be created now, without creating it. On refusal, returns the
    ///         encoded error (for front ends and allocators).
    function canCreate(address collateralToken, uint256 lltv) external view returns (bool ok, bytes memory reason) {
        try this.check(collateralToken, lltv) {
            return (true, "");
        } catch (bytes memory r) {
            return (false, r);
        }
    }

    /// @notice External check entry point (canCreate calls it through try/catch).
    function check(address collateralToken, uint256 lltv) external view {
        _requirePassing(collateralToken, lltv);
    }

    /// @dev Order is fixed: NoFreshCheck, AssumptionsViolated, TooFewAssumptions, AssumptionUnknown,
    ///      LltvAboveSuggested. A FAIL is reported before an UNKNOWN, so a token that fails a check keeps the
    ///      same revert reason whatever else is unknown.
    ///      A maxLltv of UNKNOWN_VALUE means the check has no suggested maximum on record (for example, no burn
    ///      scenario was replayed), so this contract does not limit the LLTV; Morpho's LLTV allowlist still applies.
    function _requirePassing(address token, uint256 lltv) internal view returns (ShortweightRegistry.Check memory c) {
        if (!registry.isFresh(token, maxAge)) revert NoFreshCheck(token);
        c = registry.latestCheck(token);
        if (c.violated > 0) revert AssumptionsViolated(token, c.violated);
        if (c.assumptionsTotal < requiredKnown) revert TooFewAssumptions(token, c.assumptionsTotal, requiredKnown);
        for (uint8 i; i < requiredKnown; ++i) {
            if (uint8((c.statuses >> (uint256(i) * 4)) & 0xF) == STATUS_UNKNOWN) revert AssumptionUnknown(token, i);
        }
        if (c.maxLltv != UNKNOWN_VALUE && lltv > c.maxLltv) revert LltvAboveSuggested(lltv, c.maxLltv);
    }
}
