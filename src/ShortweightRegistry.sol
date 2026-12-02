// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

/// @title ShortweightRegistry
/// @notice 記錄「代幣對借貸協議代幣假設」的體檢結果，讓策展人、金庫 allocator 或建市場合約在上架前查詢。
/// @dev 每條假設的結果用 4 bit 打包在一個 uint256（最多 64 條）。違反條數由合約自己從打包結果數出來，
///      不接受呼叫者自報，避免「結論列」和「逐條結果」對不上。
///      權限持有者名單（例如 BURNER_ROLE 的地址）以雜湊記錄；體檢者之後回報新的名單雜湊時，
///      若和體檢當時不同，`isFresh` 立刻回 false（＝要重新體檢）。
contract ShortweightRegistry {
    /// @notice 每條假設的結果。0 保留給「沒有這一條」，所以有效值是 1～4。
    uint8 public constant PASS = 1;
    uint8 public constant FAIL = 2;
    uint8 public constant WARN = 3;
    uint8 public constant UNKNOWN = 4;

    /// @notice 建議值讀不到時寫這個（報告上顯示 Unknown）。
    uint256 public constant UNKNOWN_VALUE = type(uint256).max;

    uint8 internal constant MAX_ASSUMPTIONS = 64;

    /// @notice 體檢者送進來的內容。
    struct CheckInput {
        uint256 chainId; // 被體檢的鏈（Robinhood Chain 主網為 4663）
        uint256 forkBlock; // 分叉區塊號
        uint32 assumptionsVersion; // 假設清單版本（假設文字改了就加 1）
        uint8 assumptionsTotal; // 測了幾條
        uint256 statuses; // 第 i 條（從 0 起）放在 bit [4i, 4i+4)
        bytes32 roleHoldersHash; // 體檢當時的權限持有者名單雜湊
        bytes32 reportHash; // 報告 JSON 的 SHA-256
        uint256 supplyCapUsdg; // 建議 supply cap（USDG 最小單位，6 位小數）；讀不到用 UNKNOWN_VALUE
        uint256 maxLltv; // 建議 LLTV（1e18 = 100%，只適用新市場）；讀不到用 UNKNOWN_VALUE
        string reportURI; // 報告位置
    }

    /// @notice 存在鏈上的一筆體檢。
    struct Check {
        uint256 chainId;
        uint256 forkBlock;
        uint32 assumptionsVersion;
        uint8 assumptionsTotal;
        uint8 violated; // 由 statuses 數出來的 FAIL 條數
        uint256 statuses;
        bytes32 roleHoldersHash;
        bytes32 reportHash;
        uint256 supplyCapUsdg;
        uint256 maxLltv;
        uint64 recordedAt; // 寫入時的 block.timestamp
        address checker;
        string reportURI;
    }

    address public owner;
    address public pendingOwner;
    mapping(address account => bool) public isChecker;

    mapping(address token => Check[]) internal _history;
    /// @notice 體檢者最近一次回報的權限持有者名單雜湊（寫入體檢時同步更新）。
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

    // ---------------------------------------------------------------- 管理

    function setChecker(address account, bool allowed) external onlyOwner {
        if (account == address(0)) revert ZeroAddress();
        isChecker[account] = allowed;
        emit CheckerSet(account, allowed);
    }

    /// @notice 兩步移轉擁有者：先指定，對方再接受，避免打錯地址鎖死。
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

    // ---------------------------------------------------------------- 寫入

    /// @notice 寫入一筆體檢。違反條數由合約從 statuses 數出來。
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

    /// @notice 體檢者回報「現在」的權限持有者名單雜湊。和最近一次體檢不同時，該代幣變成要重新體檢。
    function attestRoleHolders(address token, bytes32 roleHoldersHash) external onlyChecker {
        currentRoleHoldersHash[token] = roleHoldersHash;
        uint256 n = _history[token].length;
        bool changed = n > 0 && _history[token][n - 1].roleHoldersHash != roleHoldersHash;
        emit RoleHoldersAttested(token, roleHoldersHash, changed);
    }

    // ---------------------------------------------------------------- 讀取

    function checkCount(address token) external view returns (uint256) {
        return _history[token].length;
    }

    function checkAt(address token, uint256 index) external view returns (Check memory) {
        uint256 n = _history[token].length;
        if (index >= n) revert IndexOutOfRange(index, n);
        return _history[token][index];
    }

    /// @notice 最近一次體檢；沒有體檢紀錄時 revert。
    function latestCheck(address token) public view returns (Check memory) {
        uint256 n = _history[token].length;
        if (n == 0) revert NoCheck(token);
        return _history[token][n - 1];
    }

    /// @notice 有體檢、沒過期、而且權限名單沒變，才算「新鮮」。
    function isFresh(address token, uint256 maxAge) public view returns (bool) {
        uint256 n = _history[token].length;
        if (n == 0) return false;
        Check storage c = _history[token][n - 1];
        if (block.timestamp - c.recordedAt > maxAge) return false;
        return currentRoleHoldersHash[token] == c.roleHoldersHash;
    }

    /// @notice 最近一次體檢裡第 i 條（從 0 起）的結果；沒有紀錄時 revert。
    function statusOf(address token, uint8 assumptionIndex) external view returns (uint8) {
        Check memory c = latestCheck(token);
        if (assumptionIndex >= c.assumptionsTotal) return 0;
        return uint8((c.statuses >> (uint256(assumptionIndex) * 4)) & 0xF);
    }

    // ---------------------------------------------------------------- 內部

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
