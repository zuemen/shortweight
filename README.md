# Shortweight：上架前，拿借貸協議自己寫的代幣假設，在分叉上逐條驗這檔代幣

> 比賽：Arbitrum Open House São Paulo Online Buildathon（HackQuest）｜狀態：M1 開發中（2026-12-02）｜demo：本機 `web/`（尚未部署）｜影片：未錄
> 起手範本：competition-kb `templates/competition-starter`。交件前把未定的欄位補齊。

## 問題
Morpho Blue 的介面檔寫明「The token balance of Morpho should only decrease on `transfer` and `transferFrom`. In particular, tokens with burn functions are not supported.」（IMorpho.sol L108–109）。Robinhood Chain 上的 NVDA 股票代幣有 `burn(address,uint256)`，在 2026-12-02 的分叉區塊 127,835,253 上，有 5 個權限地址能直接扣 Morpho 的餘額；同一區塊 Morpho 持有 5,067.01 NVDA、有擔保品的部位 95 個。所有數字與重跑指令見 `docs/數字出處.md`。

## 我們做了什麼
1. **假設檢查（A1～A6）**：`test/checks/AssumptionChecks.sol` 把 Morpho 寫的代幣假設（A1 餘額只因轉帳減少、A2 轉多少到多少、A3 轉帳不回呼）與發行人能力（A4 暫停／凍結、A5 乘數往下、A6 報價暫停旗標）寫成可對任何代幣、任何保管地址執行的檢查。
2. **擠兌重播（F2）**：在分叉上用權限持有者扣量 0.1%、1%、5%、10%，讓所有部位由小到大提領，數誰領不到。
3. **建議上限（F3）**：`tools/shortweight_f3.py` 依 `F3_算法.md` 算建議 supply cap（USDG）與新市場的 LLTV，每個數字附算式；讀不到就寫 Unknown。
4. **登錄合約（F4、F8）**：`src/ShortweightRegistry.sol` 記錄每次體檢（違反條數由合約自己從逐條結果數出來）與權限名單雜湊，`isFresh` 在名單變動或過期時回 false；`src/GuardedMarketCreator.sol` 示範「建市場前先查、違反就不建」。
5. **報告頁（F6）**：`web/` 只讀預先算好的報告 JSON，Check／Report／Registry 三個分頁。

### 目前結果（實測，2026-12-02）

| 項目 | NVDA（區塊 127,835,253） | WETH 對照組（區塊 127,838,612） |
|---|---|---|
| 違反假設 | 1／6（A1 FAIL） | 0／6 |
| A4／A5／A6 | WARN／WARN／WARN | PASS／PASS／UNKNOWN |
| 扣量 5% 後領不到的部位 | 1／95，3,212.29 NVDA | 不適用（沒有扣量函式） |
| 建議 supply cap（示範假設值） | 118,125.72 USDG | Unknown |
| 建議 LLTV（新市場） | 62.5% | Unknown |
| GuardedMarketCreator 建新市場 | 擋下（AssumptionsViolated） | 建立成功 |

| 品質門檻（實測 2026-12-02，commit d129875；原始輸出見 `docs/品質門檻_20261202.md`） | 數字 |
|---|---|
| 突變測試 | 8 種代幣變體，抓到 8／8（`out-reports/mutation.json`） |
| `forge coverage`（src/，門檻 ≥ 90%） | 行 100%（93/93）、分支 100%（20/20） |
| invariant 測試（ShortweightRegistry） | 3 條（權限名單變了 `isFresh` 一定 false 等），各 128 runs × 32 depth，0 revert |
| slither 0.11.6（門檻：無 High） | High 0、Medium 0、Low 3、Informational 1 |

## 怎麼跑
```bash
git submodule update --init --recursive
forge test                                    # 單元、invariant、突變測試（分叉體檢沒設 SW_CONFIG 會跳過）
python -I -m unittest discover -s tools/tests -p "test_*.py"   # F3 算法＋報告可重現（raw 重產須等於 web/reports）

# 重跑報告裡的分叉體檢（公開節點約 11 分鐘後就不給舊區塊的狀態，所以 repo 附了 foundry 的狀態快取）
mkdir -p ~/.foundry/cache/rpc/4663 && cp snapshots/rpc-cache/4663/127835253 ~/.foundry/cache/rpc/4663/
SW_CONFIG=config/NVDA.json forge test --match-test test_fork_check \
  --fork-url https://rpc.mainnet.chain.robinhood.com --fork-block-number 127835253 -vv
python -I tools/build_report.py out-reports/NVDA-127835253.raw.json

# 對最新區塊跑一檔新代幣（要在約 10 分鐘內跑完）
python -I tools/make_config.py <代幣地址> <代號>
SW_CONFIG=config/<代號>.json forge test --match-test test_fork_check \
  --fork-url https://rpc.mainnet.chain.robinhood.com --fork-block-number <最新區塊減 30> -vv

# 寫進本機 anvil 上的登錄合約（只用 anvil 預設、已解鎖的測試帳號）並看 demo
python -I tools/record_local.py
cd web && python -m http.server 8765        # 開 http://127.0.0.1:8765/
```
注意：Windows 上專案路徑含非 ASCII 字元時 solc 會失敗（`os error 232`），請放在純英文路徑。

## 賽前既有與賽期新寫
- 賽前既有：分叉重現研究腳本（比賽資料夾 `03_參考資料/_腳本/`，不在本 repo）。
- **本 repo 的程式在 2026-12-02 開始寫，早於建置期（2027-02-08）**。條款 3.1 允許「existing work that has been adjusted during the Buildathon」，但要能指出賽期內新寫的部分；建置期開始前要打 tag `pre-ArbitrumSP2027`，README 這一節屆時改寫成「tag 之前／之後」。

## 限制與下一步
- 只在本機分叉與本機 anvil 跑過；登錄合約還沒部署到任何公開鏈（部署鏈待本人決定）。
- 扣量函式用已知名字（burn、adminBurn、burnFrom）加 30 天時間跳躍來測，換名字的扣量函式可能漏掉；可升級合約之後換程式碼也不在檢查範圍。
- F3 的 x、b、A 是示範值（`config/assumptions.json`），本人還沒定。
- 重跑舊區塊需要公開節點還連得上（取鏈 ID 與區塊頭），但不需要它保留歷史狀態。

## 致謝與授權
- 本作品授權：待定（`LICENSE.md`）
- 第三方：forge-std（MIT／Apache-2.0）、IBM Plex 字型（SIL OFL 1.1，Google Fonts），見 `docs/第三方素材與授權.md`
- AI 工具使用：見 `docs/AI使用聲明.md`

## 出處
見 `docs/數字出處.md`。
