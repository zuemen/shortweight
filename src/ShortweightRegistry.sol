// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

/// @title ShortweightRegistry
/// @notice Stores checks of a token against a lending protocol's token assumptions, so curators, vault allocators
///         or market-creation contracts can look them up before listing.
/// @dev Each result is packed as 4 bits in one uint256 (up to 64 assumptions). The contract counts violations from
///      the packed results itself instead of trusting a caller-supplied number, so the summary cannot disagree with
///      the per-assumption results.
///      Role holders (e.g. BURNER_ROLE addresses) are stored as a hash. When a checker later attests a different
///      hash, `isFresh` returns false at once, meaning the token needs a new check.
contract ShortweightRegistry {
    /// @notice Per-assumption results. 0 means "no such assumption", so valid values are 1-4.
    uint8 public constant PASS = 1;
    uint8 public constant FAIL = 2;
    uint8 public constant WARN = 3;
    uint8 public constant UNKNOWN = 4;

    /// @notice Written when a suggested value is unavailable (shown as Unknown in the report).
    uint256 public constant UNKNOWN_VALUE = type(uint256).max;

    uint8 internal constant MAX_ASSUMPTIONS = 64;

    /// @notice What a checker submits.
    struct CheckInput {
        uint256 chainId; // chain that was checked (4663 for Robinhood Chain mainnet)
        uint256 forkBlock; // fork block number
        uint32 assumptionsVersion; // assumption list version (bumped when the wording changes)
        uint8 assumptionsTotal; // number of assumptions tested
        uint256 statuses; // result i (0-based) at bits [4i, 4i+4)
        bytes32 roleHoldersHash; // role-holder hash at check time
        bytes32 reportHash; // SHA-256 of the report JSON
        uint256 supplyCapUsdg; // suggested supply cap (USDG base units, 6 decimals); UNKNOWN_VALUE if unavailable
        uint256 maxLltv; // suggested LLTV (1e18 = 100%, new markets only); UNKNOWN_VALUE if unavailable
        string reportURI; // report location
    }

    /// @notice A check as stored on chain.
    struct Check {
        uint256 chainId;
        uint256 forkBlock;
        uint32 assumptionsVersion;
        uint8 assumptionsTotal;
        uint8 violated; // number of FAIL results counted from statuses
        uint256 statuses;
        bytes32 roleHoldersHash;
        bytes32 reportHash;
        uint256 supplyCapUsdg;
        uint256 maxLltv;
        uint64 recordedAt; // block.timestamp when recorded
        address checker;
        string reportURI;
    }

    address public owner;
    address public pendingOwner;
    mapping(address account => bool) public isChecker;

    mapping(address token => Check[]) internal _history;
    /// @notice Latest role-holder hash attested by a checker (also updated when a check is recorded).
    mapping(address token => bytes32) public currentRoleHoldersHash;

    event CheckerSet(address indexed account, bool allowed);
    event OwnershipTransferStarted(address indexed from, address indexed to);
    event OwnershipTransferred(address indexed from, address indexed to);
    event CheckRecorded(
        address indexed token,
        uint256 indexed index,
        address indexed checker,
        uint256 forkBlock,
        uint8 violated,
        bytes32 reportHash
    );
    event RoleHoldersAttested(address indexed token, bytes32 roleHoldersHash, bool changedSinceLastCheck);

    error NotOwner();
    error NotPendingOwner();
    error NotChecker();
    error ZeroAddress();
    error BadAssumptionsTotal(uint8 total);
    error BadStatus(uint8 index, uint8 status);
    error StatusBeyondTotal();
    error NoCheck(address token);
    error IndexOutOfRange(uint256 index, uint256 length);

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    modifier onlyChecker() {
        if (!isChecker[msg.sender]) revert NotChecker();
        _;
    }

    constructor(address initialOwner) {
        if (initialOwner == address(0)) revert ZeroAddress();
        owner = initialOwner;
        emit OwnershipTransferred(address(0), initialOwner);
    }

    // ---------------------------------------------------------------- admin

    function setChecker(address account, bool allowed) external onlyOwner {
        if (account == address(0)) revert ZeroAddress();
        isChecker[account] = allowed;
        emit CheckerSet(account, allowed);
    }

    /// @notice Two-step ownership transfer: nominate, then the nominee accepts, so a typo cannot lock the contract.
    function transferOwnership(address to) external onlyOwner {
        pendingOwner = to;
        emit OwnershipTransferStarted(owner, to);
    }

    function acceptOwnership() external {
        if (msg.sender != pendingOwner) revert NotPendingOwner();
        emit OwnershipTransferred(owner, msg.sender);
        owner = msg.sender;
        pendingOwner = address(0);
    }

    // ---------------------------------------------------------------- writes

    /// @notice Records a check. The violated count is derived from statuses.
    function recordCheck(address token, CheckInput calldata input) external onlyChecker returns (uint256 index) {
        if (token == address(0)) revert ZeroAddress();
        uint8 violated = _validateAndCountFails(input.assumptionsTotal, input.statuses);

        Check storage c = _history[token].push();
        c.chainId = input.chainId;
        c.forkBlock = input.forkBlock;
        c.assumptionsVersion = input.assumptionsVersion;
        c.assumptionsTotal = input.assumptionsTotal;
        c.violated = violated;
        c.statuses = input.statuses;
        c.roleHoldersHash = input.roleHoldersHash;
        c.reportHash = input.reportHash;
        c.supplyCapUsdg = input.supplyCapUsdg;
        c.maxLltv = input.maxLltv;
        c.recordedAt = uint64(block.timestamp);
        c.checker = msg.sender;
        c.reportURI = input.reportURI;

        currentRoleHoldersHash[token] = input.roleHoldersHash;

        index = _history[token].length - 1;
        emit CheckRecorded(token, index, msg.sender, input.forkBlock, violated, input.reportHash);
    }

    /// @notice A checker attests the current role-holder hash. If it differs from the latest check, the token needs a new check.
    function attestRoleHolders(address token, bytes32 roleHoldersHash) external onlyChecker {
        currentRoleHoldersHash[token] = roleHoldersHash;
        uint256 n = _history[token].length;
        bool changed = n > 0 && _history[token][n - 1].roleHoldersHash != roleHoldersHash;
        emit RoleHoldersAttested(token, roleHoldersHash, changed);
    }

    // ---------------------------------------------------------------- reads

    function checkCount(address token) external view returns (uint256) {
        return _history[token].length;
    }

    function checkAt(address token, uint256 index) external view returns (Check memory) {
        uint256 n = _history[token].length;
        if (index >= n) revert IndexOutOfRange(index, n);
        return _history[token][index];
    }

    /// @notice Latest check; reverts if there is none.
    function latestCheck(address token) public view returns (Check memory) {
        uint256 n = _history[token].length;
        if (n == 0) revert NoCheck(token);
        return _history[token][n - 1];
    }

    /// @notice Fresh means: a check exists, it is not older than maxAge, and the role holders have not changed.
    function isFresh(address token, uint256 maxAge) public view returns (bool) {
        uint256 n = _history[token].length;
        if (n == 0) return false;
        Check storage c = _history[token][n - 1];
        if (block.timestamp - c.recordedAt > maxAge) return false;
        return currentRoleHoldersHash[token] == c.roleHoldersHash;
    }

    /// @notice Result i (0-based) of the latest check; reverts if there is no check.
    function statusOf(address token, uint8 assumptionIndex) external view returns (uint8) {
        Check memory c = latestCheck(token);
        if (assumptionIndex >= c.assumptionsTotal) return 0;
        return uint8((c.statuses >> (uint256(assumptionIndex) * 4)) & 0xF);
    }

    // ---------------------------------------------------------------- internal

    function _validateAndCountFails(uint8 total, uint256 statuses) internal pure returns (uint8 fails) {
        if (total == 0 || total > MAX_ASSUMPTIONS) revert BadAssumptionsTotal(total);
        for (uint8 i = 0; i < total; ++i) {
            uint8 s = uint8((statuses >> (uint256(i) * 4)) & 0xF);
            if (s < PASS || s > UNKNOWN) revert BadStatus(i, s);
            if (s == FAIL) ++fails;
        }
        if (total < MAX_ASSUMPTIONS && (statuses >> (uint256(total) * 4)) != 0) revert StatusBeyondTotal();
    }
}
