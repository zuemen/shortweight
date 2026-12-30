# 短秤 Shortweight

> 以英文版 README.md 為準；本檔只同步有變的數字與雜湊，同步到 commit 5d0c36f。

上架前，拿借貸協議自己寫的代幣假設，在分叉上逐條驗這檔代幣。

英文版（主要版本）：[README.md](../../README.md)。

## 問題

2026-03-22，攻擊者取得 Resolv 鑄幣流程的簽署權限，用兩筆各 100,000 USDC 的存款鑄出 8,000 萬枚 USR（[日本金融廳網站上的 Deloitte Tohmatsu 研究，案例 7，第 49 頁](https://www.fsa.go.jp/policy/bgin/ResearchPaper_dtc_20260630_en.pdf)）。那是未授權的鑄幣，不是銷毀，短秤也擋不下那次事件；它說明的是：代幣的供給可以從發行方那一側改變，而價格與流動性檢查看不到。

股票代幣也有發行方這一側，而且是設計好的權限。Robinhood 2026-11-09 的公開說明書補充寫明，轉嫁費用的方式「may include proportionately reducing the number of Products held by such Investors」（[第 1 頁](https://cdn.robinhood.com/assets/robinhood/legal/rhj_base_prospectus_supplement_09_november_2026.pdf)）。我們還沒看到實際使用。

Morpho Blue 的介面檔寫明擔保品代幣要符合的條件：

> The token balance of Morpho should only decrease on `transfer` and `transferFrom`. In particular, tokens with burn functions are not supported.
>
> [IMorpho.sol L108-109](https://github.com/morpho-org/morpho-blue/blob/27dce71d3654fbd9d0816b3714cec8eb26290b22/src/interfaces/IMorpho.sol#L104-L120)

Morpho Blue 不需許可，鏈上沒有任何機制強制這條假設；任何人都能替任何代幣開市場，由策展人決定上架什麼。

Robinhood Chain 上的 NVDA 股票代幣有 `burn(address,uint256)`。在分叉區塊 127,835,253（2026-12-02），代幣的權限持有者可以直接扣 Morpho 的餘額。同一區塊 Morpho 持有 5,067.01 NVDA、有擔保品的部位 95 個，有 3 個權限持有者可以對 Morpho 的餘額呼叫 `burn`。

在分叉上扣 5% 後，Morpho 比帳上欠存款人的少 224.51 NVDA。由小到大重播提領時，94 個部位領得完，最後一個（3,212.29 NVDA）領不完；換提領順序只會換人卡住，缺口大小不變。這是分叉上示範的能力；我們沒有掃描鏈上過去是否有對持有人的 burn。

## 怎麼運作

1. 假設檢查（A1～A6）：`test/checks/AssumptionChecks.sol` 把 Morpho 寫的四條代幣假設寫成檢查：A1 餘額只因轉帳減少（IMorpho.sol L108-109）、A2 轉多少到多少（L111-112）、A3 轉帳不回呼（L110）、A4 轉帳不可 revert（L117-120，liveness 段）；另兩條看發行人能力：A5 乘數可往下調、A6 報價暫停旗標只是建議性質。可對任何代幣、任何保管地址在分叉上執行。
2. 擠兌重播：在分叉上由權限持有者扣 0.1%、1%、5%、10%，所有部位由小到大提領，數誰領不到。
3. 建議上限：`tools/shortweight_f3.py` 算建議 supply cap（USDG）與新市場的最高 LLTV，每個數字附算式；讀不到就寫 Unknown。算法見 [docs/supply-cap-method.md](../supply-cap-method.md)。
4. 登錄合約：`src/ShortweightRegistry.sol` 記錄每次體檢，違反條數由合約從逐條結果數出，並存權限名單雜湊；有 checker 回報不同的名單雜湊或體檢過期時 `isFresh` 回 false。名單要有人重查並回報，鏈上不會自己偵測角色變動。
5. 建市場前先查：`src/GuardedMarketCreator.sol` 只在代幣有未過期、沒有 FAIL、LLTV 不超過建議值的體檢時才呼叫 Morpho 的 `createMarket`。
6. 報告頁：`web/` 讀預先算好的報告 JSON，分 Check、Report、Registry 三頁。

### 結果

| | NVDA（區塊 127,835,253） | WETH 對照組（區塊 127,838,612） |
|---|---|---|
| 違反假設 | 1／6（A1 FAIL） | 0／6 |
| A4／A5／A6 | WARN／WARN／WARN | PASS／PASS／UNKNOWN |
| 扣 5% 後領不到的部位 | 1／95，3,212.29 NVDA | 不適用（沒有扣量函式） |
| 建議 supply cap（示範輸入值） | 118,125.72 USDG | Unknown |
| 新市場最高 LLTV | 62.5% | Unknown |
| GuardedMarketCreator 建新市場 | 擋下（AssumptionsViolated） | 建立成功 |

每個數字與重跑指令見 [docs/sources.md](../sources.md)。

## 為什麼在 Arbitrum

- Robinhood Chain 是 Arbitrum chain：「Robinhood Chain is an Arbitrum Layer-2 Chain built on Ethereum.」（[Robinhood Chain 文件](https://docs.robinhood.com/chain/connecting)）。被體檢的是它的股票代幣，所有分叉都是 Robinhood Chain 主網（chain ID 4663）。
- 股票代幣有一般 ERC-20 沒有的發行人權限：`uiMultiplier()` 與報價暫停旗標（[stock tokens](https://docs.robinhood.com/chain/stock-tokens)、[oracles and price feeds](https://docs.robinhood.com/chain/oracles-and-price-feeds)）。A5、A6 在分叉上示範這兩項；權限名單從代幣的 `ACCESS_CONTROLLED_REGISTRY` 讀。
- Morpho Blue 已在 Robinhood Chain 上架這些代幣：光 NVDA 就是 20 個市場的擔保品。
- USDG：Paxos 在 Arbitrum One 與 Robinhood Chain 發行 USDG（[Global Dollar](https://globaldollar.com/global-dollar)）。受影響的 NVDA 市場借出 USDG，所以上限與曝險都以 USDG 計，登錄合約也存 `supplyCapUsdg`。
- 部署鏈：Arbitrum Sepolia 與 Robinhood Chain 測試網，兩條都部署；目前還沒部署，排在建置期。合約是一般 Solidity，兩條測試網都有官方 USDG。

## 如何重跑

指令同英文版 README「How to reproduce」。Windows 上專案路徑含非 ASCII 字元時 solc 會失敗（`os error 232`），請放在純英文路徑。

## 品質門檻

| 項目 | 結果 |
|---|---|
| 突變測試 | 8 種代幣變體，抓到 8／8 |
| src/ 行覆蓋率 | 100%（97/97） |
| src/ 分支覆蓋率 | 100%（22/22） |
| 登錄合約 invariant | 3 條，各 128 runs × depth 32，0 revert |
| Slither 0.11.6 | High 0、Medium 0、Low 3 |

原始輸出見 [docs/quality.md](../quality.md)（重新量測於 commit 0569cc8）。

## 發展藍圖

| 現在 | 下一步 |
|---|---|
| 扣量函式用名字（`burn`、`adminBurn`、`burnFrom`）加 30 天時間跳躍來測 | 從已驗證原始碼找出會減少餘額的函式 |
| 一次一檔代幣 | 批次跑所有當 Morpho 擔保品的股票代幣 |
| 檢查分叉區塊當下的程式碼 | proxy 升級時自動重查 |
| 紀錄寫在本機鏈 | 公開部署到 Arbitrum chain 並驗證原始碼 |
| 重跑舊區塊仍要公開節點提供鏈 ID 與區塊頭 | 用固定的狀態檔完全離線重跑 |

## 賽前既有與建置期新增

條款允許在建置期延伸既有作品。repo 在 2026-11-12 建立（骨架：README、CI、個資掃描），檢查、合約與報告頁從 2026-12-02 開始寫，早於建置期；建置期 2027-02-08 開始前，到當時為止的內容會打 tag `pre-ArbitrumSP2027`，建置期的工作可用 `git diff pre-ArbitrumSP2027..HEAD --stat` 對照。

賽前既有：假設檢查、擠兌重播、supply cap 算法、兩支合約、報告頁。repo 建立前做的分叉研究不在這裡。

建置期預計新增：在 Arbitrum chain 公開部署並驗證原始碼、引用官方測試網 USDG 的建市場示範、登錄合約改用 ArbSys 記 L2 區塊號、以 Chainlink 官方報價對照 Morpho 市場預言機。

## 致謝與授權

- 授權：MIT，見 [LICENSE.md](../../LICENSE.md)。
- 第三方：forge-std（MIT／Apache-2.0）、IBM Plex 字型（SIL OFL 1.1），見 [docs/third-party.md](../third-party.md)。
- AI 工具使用：見 [docs/ai-use.md](../ai-use.md)。
