# limbus-auto

Limbus Company **普通鏡牢（Normal Mirror Dungeon）** 全自動工具：看遊戲畫面辨識目前在哪一步，再用模擬滑鼠／鍵盤操作，從大廳進場一路打到結算領獎，可以設定連跑多輪。需求共識見 `docs/consensus.md`。

> 目前 repo 是 private：要給別人用，請 repo 擁有者（FishingonLogs）在 GitHub 把對方加為 collaborator，對方才能 clone。

## 執行環境

- Windows 10／11
- Steam 版 Limbus Company，**遊戲語言設為英文**（畫面辨識只支援英文介面）
- 遊戲用**視窗模式**，畫面比例 16:9、寬度至少 1280。GUI 預設會自動把遊戲視窗調成 16:9（策略設定可關）
- 執行期間遊戲必須在前景：工具會自己把遊戲切到最前面，**跑的時候不要動滑鼠鍵盤**（一動就會暫停，見下方「安全機制」）

## 安裝（第一次）

1. 安裝 [uv](https://docs.astral.sh/uv/)（Python 套件管理工具）：在 PowerShell 執行
   ```
   winget install --id=astral-sh.uv -e
   ```
   裝完重開 PowerShell。uv 會自己下載需要的 Python 3.12，不用另外裝 Python。
2. 取得程式並安裝套件：
   ```
   git clone https://github.com/FishingonLogs/limbus-auto.git
   cd limbus-auto
   uv sync
   ```
   之後要更新：在同一個資料夾執行 `git pull`，再執行一次 `uv sync`。

## 開跑前的遊戲準備

- 已解鎖普通鏡牢，**隊伍先在遊戲裡編好**，記住是第幾隊（GUI 的「隊伍欄位」要填同一個數字）
- 星光（Starlight）加成：工具會依設定點上排的第幾張，可在 GUI 改
- 遊戲裡**不要開「Activate Gift Search」**（工具不觀測 EGO 飾品）
- 鍵位用遊戲預設（戰鬥用 `P` 選勝率、`Enter` 開打）
- 腦啡肽（Enkephalin）要夠結算領獎用；不夠時工具會停下，**絕不會用狂氣（Lunacy）補**
- 遊戲停在**大廳**開始最穩；如果正在鏡牢裡，也可以直接按開始，工具會從目前畫面接著跑

## 使用方式（GUI）

1. 先開遊戲，再雙擊 `start_gui.bat` 開啟 GUI（或在資料夾裡執行 `uv run python -m limbus_auto.gui`）
2. 「系統」頁確認有偵測到遊戲視窗
3. 「策略設定」頁確認隊伍欄位、關鍵字權重、主題包黑白名單、商店設定等，改完按儲存
4. 回「儀表板」，用 `−`／`＋` 設定要跑幾輪，按「▶ 開始」
5. 跑完會回到大廳，GUI 顯示結果並跳出 Windows 通知

| 頁面 | 用途 |
|---|---|
| 儀表板 | 開始／繼續／停止、輪數、即時紀錄、最近決策、目前畫面（可疊顯示辨識框） |
| 策略設定 | 隊伍、輪數、關鍵字權重（含無關鍵字）、主題包黑白名單、星光、商店、事件選項覆寫、動作間隔、結算 |
| 資料 | 飾品／事件／主題包資料查詢，與「更新 wiki 資料」 |
| 紀錄與證據 | 每輪結果、決策、關鍵幀截圖（停下時從這裡看停在哪） |
| 系統 | 遊戲視窗偵測、通知開關與測試 |

設定存在 `profiles/default.toml`。

## 安全機制

- **F10**：緊急停止（連跑的後續輪數也一起停）
- **動到滑鼠或鍵盤 → 自動暫停**。處理完按 GUI 的「▶ 繼續」，工具會重新看畫面再接著跑，不會自己恢復
- **戰敗**：自動選「Accept results」結算領獎；還有下一輪就接著跑，最後一輪就結束。不會按「Retry」。如果戰敗後的畫面認不出來，就停下、留截圖並通知
- **看到要用狂氣（Lunacy）的彈窗：立即停止，什麼都不點**
- 伺服器錯誤彈窗會自動按 Retry，連續 3 次還失敗才停
- 不碰抽卡、付費貨幣與鏡牢以外的功能

## 停下來了怎麼辦

- GUI「上一輪結果」會顯示停止原因，「紀錄與證據」頁可以看當時的截圖與決策
- 每輪的紀錄在 `traces/run_*`（關鍵幀；停止時另存最後 30 幀與完整事件）
- 遇到認不出來的事件，最後一幀會存到 `captures/pending/`，方便之後補規則
- 常見原因：腦啡肽不足（`resource_short`）、畫面停在工具不認得的地方（`unknown`）、使用者動到滑鼠（暫停中，按繼續即可）

## 命令列（開發用）

```
uv run python -m limbus_auto.dev detect --live          # 認目前畫面
uv run python -m limbus_auto.dev run --until run_end    # 跑一整輪
uv run python -m limbus_auto.dev run --until run_end --runs 3
uv run python -m limbus_auto.dev run --until run_end --dry-run   # 只截圖判斷、不送任何輸入
uv run python -m limbus_auto.catalog sync               # 更新 wiki 資料（飾品、事件、主題包）
uv run pytest -q tests/unit                             # 單元測試
```

## 授權

AGPL-3.0；第三方素材與資料來源見 `NOTICE.md`。遊戲文字與圖示屬於 Project Moon，wiki 圖示不放在 repo 裡（需要時用 `catalog sync` 下載）。
