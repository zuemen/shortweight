// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

/// @notice 標準 ERC-20（對照組）：只有轉帳會改餘額，沒有暫停、乘數、回呼。
/// 下面每個變體只改一個地方，用來驗證檢查套件抓得到（突變測試）。
contract StandardToken {
    string public name;
    string public symbol;
    uint8 public constant decimals = 18;
    address public owner;
    uint256 public totalSupply;
    mapping(address => uint256) internal _bal;
    mapping(address => mapping(address => uint256)) public allowance;

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner, address indexed spender, uint256 value);

    constructor(string memory n, string memory s) {
        name = n;
        symbol = s;
        owner = msg.sender;
    }

    modifier onlyOwner() {
        require(msg.sender == owner, "not owner");
        _;
    }

    function mint(address to, uint256 amt) external onlyOwner {
        totalSupply += amt;
        _bal[to] += amt;
        emit Transfer(address(0), to, amt);
    }

    function balanceOf(address a) public view virtual returns (uint256) {
        return _bal[a];
    }

    function approve(address sp, uint256 amt) external returns (bool) {
        allowance[msg.sender][sp] = amt;
        emit Approval(msg.sender, sp, amt);
        return true;
    }

    function transfer(address to, uint256 amt) external returns (bool) {
        _transfer(msg.sender, to, amt);
        return true;
    }

    function transferFrom(address from, address to, uint256 amt) external returns (bool) {
        uint256 a = allowance[from][msg.sender];
        if (a != type(uint256).max) allowance[from][msg.sender] = a - amt;
        _transfer(from, to, amt);
        return true;
    }

    function _transfer(address from, address to, uint256 amt) internal virtual {
        _bal[from] -= amt;
        _bal[to] += amt;
        emit Transfer(from, to, amt);
    }
}

/// M1：發行人可以從任意地址扣量（對應 A1）。
contract MutantIssuerBurn is StandardToken("Issuer burn", "MBURN") {
    function burn(address from, uint256 amt) external onlyOwner {
        _bal[from] -= amt;
        totalSupply -= amt;
        emit Transfer(from, address(0), amt);
    }
}

/// M2：轉帳收 1% 手續費（對應 A2）。
contract MutantFeeOnTransfer is StandardToken("Fee on transfer", "MFEE") {
    function _transfer(address from, address to, uint256 amt) internal override {
        uint256 fee = amt / 100;
        _bal[from] -= amt;
        _bal[to] += amt - fee;
        _bal[owner] += fee;
        emit Transfer(from, to, amt - fee);
    }
}

/// M3：負向 rebase——餘額每天自動少 1%，沒有任何轉帳（對應 A1）。
contract MutantNegativeRebase is StandardToken("Negative rebase", "MREB") {
    uint256 public immutable start = block.timestamp;

    function _index() internal view returns (uint256) {
        uint256 d = (block.timestamp - start) / 1 days;
        if (d > 90) d = 90;
        return 1e18 - d * 1e16;
    }

    function balanceOf(address a) public view override returns (uint256) {
        return _bal[a] * _index() / 1e18;
    }

    function _transfer(address from, address to, uint256 amt) internal override {
        uint256 raw = amt * 1e18 / _index();
        _bal[from] -= raw;
        _bal[to] += raw;
        emit Transfer(from, to, amt);
    }
}

/// M4：發行人可以暫停全部轉帳（對應 A4）。
contract MutantPausable is StandardToken("Pausable", "MPAU") {
    bool public paused;

    function pause() external onlyOwner {
        paused = true;
    }

    function _transfer(address from, address to, uint256 amt) internal override {
        require(!paused, "paused");
        super._transfer(from, to, amt);
    }
}

/// M5：發行人可以凍結單一地址（黑名單，對應 A4）。
contract MutantBlacklist is StandardToken("Blacklist", "MBLK") {
    mapping(address => bool) public blacklisted;

    function blacklist(address a) external onlyOwner {
        blacklisted[a] = true;
    }

    function _transfer(address from, address to, uint256 amt) internal override {
        require(!blacklisted[from] && !blacklisted[to], "blacklisted");
        super._transfer(from, to, amt);
    }
}

/// M6：每顆代表的股數（乘數）可以往下調（對應 A5）。
contract MutantMultiplierDown is StandardToken("Multiplier down", "MMUL") {
    uint256 public multiplier = 1e18;

    function setMultiplier(uint256 m) external onlyOwner {
        multiplier = m;
    }
}

/// M7：轉帳時呼叫收件合約（ERC-777／ERC-1363 型回呼，對應 A3）。
contract MutantTransferHook is StandardToken("Transfer hook", "MHOOK") {
    function _transfer(address from, address to, uint256 amt) internal override {
        super._transfer(from, to, amt);
        if (to.code.length > 0) {
            (bool ok,) = to.call(abi.encodeWithSignature("onTokenTransfer(address,uint256)", from, amt));
            ok;
        }
    }
}

/// M8：發行人以另一個名字（adminBurn）扣量（對應 A1；驗證不只抓 burn 這個名字）。
contract MutantAdminBurn is StandardToken("Admin burn", "MABRN") {
    function adminBurn(address from, uint256 amt) external onlyOwner {
        _bal[from] -= amt;
        totalSupply -= amt;
    }
}
