# limbus-auto

Limbus Company **普通鏡牢**全自動工具（畫面辨識＋前景模擬輸入）。需求共識見 `docs/consensus.md`。

## 準備

- Windows、Steam 版、**英文介面**、視窗化，客戶區 16:9 且寬 ≥ 1280
- 隊伍事先在遊戲裡編好（預設用第 2 隊，可在 GUI 改）
- 第一次使用：在此資料夾執行 `uv sync`

## 使用

**GUI**：雙擊 `start_gui.bat`（或 `uv run python -m limbus_auto.gui`）

| 頁面 | 用途 |
|---|---|
| 儀表板 | 開始／繼續／停止、輪數、即時紀錄、最近決策、目前畫面 |
| 策略設定 | 隊伍、輪數、關鍵字權重（含無關鍵字）、主題包黑白名單、動作間隔、結算 |
| 資料 | wiki 資料版本與「更新 wiki 資料」 |
| 紀錄與證據 | 每輪結果、決策、關鍵幀截圖（卡住時從這裡看停在哪） |
| 系統 | 遊戲視窗偵測、測試通知 |

**命令列**（開發用）：

```
uv run python -m limbus_auto.dev detect --live          # 認目前畫面
uv run python -m limbus_auto.dev run --until run_end    # 跑一整輪（從大廳開始）
uv run python -m limbus_auto.dev run --until run_end --runs 3
uv run python -m limbus_auto.dev run --until run_end --dry-run   # 只看不點
uv run python -m limbus_auto.catalog sync               # 更新 wiki 資料
```

## 安全

- **F10**：緊急停止（整個連跑都停）
- 動到滑鼠／鍵盤 → 自動暫停，按 GUI「繼續」才會重新觀察後接著跑（不會自己恢復）
- 戰敗：立即停止、不按任何按鈕、留截圖並通知
- 看到付費貨幣（Lunacy）彈窗：立即停止，什麼都不點
- 不碰抽卡、付費貨幣與鏡牢以外的功能

每輪的紀錄在 `traces/run_*`（決策、關鍵幀；結束時另存最後 30 幀與完整事件）。

## 授權

AGPL-3.0；第三方素材與資料來源見 `NOTICE.md`。
