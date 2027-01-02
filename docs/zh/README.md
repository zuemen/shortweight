# 短秤 Shortweight

> 以英文版 README.md 為準；本檔只同步有變的數字與雜湊，同步到 2027-01-02 的數字。

上架前，拿借貸協議自己寫的代幣假設，在分叉上逐條驗這檔代幣。

英文版（主要版本）：[README.md](../../README.md)。

## 問題

核准沒有到期日；能銷毀擔保品的名單會變，而且沒有任何機制告訴出借人。

- **1 → 3**：能呼叫 NVDA 股票代幣 `burn` 的角色，持有地址從 1 個變 3 個（2026-10-22 第二個、11-10 第三個）。
- **247.33 NVDA**：其中一個銷毀 Morpho 持有量的 5%，就少這麼多（33,784.86 USDG，分叉上示範）。
- **37 個裡的 30 個**：還有人在借錢的市場，是在只有 1 個地址持有這個角色時開的。

股票代幣的這種權限是設計好的。Robinhood 2026-11-09 的公開說明書補充寫明，轉嫁費用的方式「may include proportionately reducing the number of Products held by such Investors」（[第 1 頁](https://cdn.robinhood.com/assets/robinhood/legal/rhj_base_prospectus_supplement_09_november_2026.pdf)）。我們還沒看到實際使用。

Morpho Blue 的介面檔寫明擔保品代幣要符合的條件：

> The token balance of Morpho should only decrease on `transfer` and `transferFrom`. In particular, tokens with burn functions are not supported.
>
> [IMorpho.sol L108-109](https://github.com/morpho-org/morpho-blue/blob/27dce71d3654fbd9d0816b3714cec8eb26290b22/src/interfaces/IMorpho.sol#L104-L120)

Morpho Blue 不需許可，鏈上沒有任何機制強制這條假設；任何人都能替任何代幣開市場，由策展人決定上架什麼。

Robinhood Chain 上的 NVDA 股票代幣有 `burn(address,uint256)`。在分叉區塊 150,480,131（2026-12-31），Morpho 持有 4,947.81 NVDA：102 個部位的擔保品 4,931.75，加上有人存進來要借給別人的 16.01；有 3 個權限持有者可以對這筆餘額呼叫 `burn`。

在分叉上扣 5% 後，Morpho 比它欠的少 247.33 NVDA（照市場預言機價格是 33,784.86 USDG）。Morpho 准許只領一部分，所以少掉的由最後領的人承擔：小的先領是 102 個部位裡的 1 個，大的先領是 99 個。順序只決定誰少拿，不影響少多少。

能做這件事的名單也會變。銷毀角色 2026-05-21 起有 1 個地址，10-22 變 2 個，11-10 變 3 個。這條鏈上 Morpho 收過的擔保品代幣裡，有 65 種共用同一份權限登記，開過 237 個市場；12 月 31 日還有人在借錢的有 37 個（合計 877,536 USDG），其中 30 個是在只有 1 個地址時開的。能鑄造的名單也在 12 月 7 日從 3 個變 8 個，但下面六條檢查沒有涵蓋鑄造。發行方加人是正常營運；重點是，核准講的是那天的名單，Morpho 的市場開了就不能改。

目前的限制：守門合約對 NVDA 這種本來就有一條不過的代幣，名單變不變都擋。「認過的名單沒變就放行，變了才擋」還沒做。

這是分叉上示範的能力，到目前為止也只是能力。我們讀了同一份權限名單下 65 種代幣從第一個區塊到 2027-01-02（區塊 151,750,929）的全部 282,747 筆銷毀：只出自 3 個地址，沒有一筆出自 Morpho。65 種代幣的「鑄造減銷毀」都和總量完全相等，所以沒有漏算。其中 282,637 筆出自一個一般帳戶，鏈上看不出它由誰管理。

## 怎麼運作

1. 假設檢查（A1～A6）：`test/checks/AssumptionChecks.sol` 把 Morpho 寫的四條代幣假設寫成檢查：A1 餘額只因轉帳減少（IMorpho.sol L108-109）、A2 轉多少到多少（L111-112）、A3 轉帳不回呼（L110）、A4 轉帳不可 revert（L117-120，liveness 段）；另兩條看發行人能力：A5 乘數可往下調、A6 報價暫停旗標只是建議性質。可對任何代幣、任何保管地址在分叉上執行。
2. 擠兌重播：在分叉上由權限持有者扣 0.1%、1%、5%、10%，所有部位由小到大提領，數誰拿到的比該拿的少、一共少幾顆（包含欠出借人的）。
3. 試算上限：`tools/shortweight_f3.py` 試算 supply cap（USDG）與新市場的最高 LLTV，每個數字附算式；讀不到就寫 Unknown。算法見 [docs/supply-cap-method.md](../supply-cap-method.md)。
4. 登錄合約：`src/ShortweightRegistry.sol` 記錄每次體檢，違反條數由合約從逐條結果數出，並存權限名單雜湊；有 checker 回報不同的名單雜湊或體檢過期時 `isFresh` 回 false。名單要有人重查並回報，鏈上不會自己偵測角色變動。
5. 建市場前先查：`src/GuardedMarketCreator.sol` 只在代幣有未過期、沒有 FAIL、LLTV 不超過建議值的體檢時才呼叫 Morpho 的 `createMarket`。
6. 報告頁：`web/` 讀預先算好的報告 JSON，分 Check、Report、Registry 三頁。

### 結果

| | NVDA（區塊 150,480,131） | WETH 對照組（區塊 150,480,880） |
|---|---|---|
| 違反假設 | 1／6（A1 FAIL） | 0／6 |
| A4／A5／A6 | WARN／WARN／WARN | PASS／PASS／UNKNOWN |
| 扣 5% 後的缺口 | 247.33 NVDA（33,784.86 USDG） | 不適用（沒有扣量函式） |
| 扣 5% 後少拿的部位 | 小的先領 1／102，大的先領 99／102 | 不適用 |
| 新市場最高 LLTV | 62.5% | Unknown |
| GuardedMarketCreator 建新市場 | 擋下（AssumptionsViolated） | 建立成功 |

表裡刻意不放 supply cap：它看出借人把什麼算成損失，同一個區塊、同一組示範輸入，兩種算法是 127,901.21 與 514,134.92 USDG。兩個都不是上架建議：這個代幣 A1 沒過，守門合約會擋下新市場。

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
