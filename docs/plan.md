# limbus-auto 實作計畫

依據：`docs/consensus.md`（需求）、`docs/research/codex-design-review.md` §5（架構草圖）。
待辦板：`9d7c0799`。

## 原則
- 套件 `src/limbus_auto/`，Python 3.12（uv 管理），`uv run pytest` 為驗收入口
- 核心（domain / imaging / perception / policy / runtime / workflows）**不依賴 GUI、不直接碰 Win32**；平台層經介面注入，測試用假截圖／假輸入／虛擬時鐘
- 每個動作：觀察 → 決策 → 動作（經唯一 executor、過停止閘門）→ 新幀驗證
- 結果型別明確：`Defeat`、`Timeout`、`Unknown`、`UserStopped`、`ResourceShort`…，不用 bool
- 座標一律用 **1920×1080 基準**；`Frame` 帶原圖、基準圖、雙向轉換、視窗幾何版本
- 不複製 AALC/LALC 程式碼；素材取自 AALC `assets/images/default/{en,share}`（2560×1440 基準 ×0.75），來源記 `NOTICE.md`
- 每期完成：測試綠燈 → commit → push

## 里程碑

| 期 | 內容 | 驗收 |
|---|---|---|
| M1 平台與基礎 | window（找 LimbusCompany 視窗、客戶區、DPI、16:9/≥1280 檢查）、capture、Frame 正規化、input executor（前景、停止閘門、持有鍵追蹤）、F10 熱鍵、使用者接管偵測、trace（環形緩衝＋失敗落地）、replay 骨架、設定 schema | 單元測試；實機冒煙：截圖存檔、F10 中止一段點擊序列 |
| M2 素材與辨識 | 素材匯入腳本（AALC en/share → 1080 基準、邏輯 ID）、ROI 模板比對＋NMS、區域 OCR、場景辨識 | 用實機截圖做離線場景辨識測試 |
| M3 catalog | wiki.gg API 同步（事件、飾品、主題包、圖示）→ `resources/catalog/`、差異報告 | 單元測試＋實際同步一次 |
| M4 進場與戰鬥 | 進鏡牢、選隊、開局飾品、戰鬥 P→Enter 閉環、戰敗偵測與停止 | 實機跑到第一場戰鬥結束 |
| M5 鏡牢決策 | 權重評分、飾品／主題包選擇、選路、事件規則、商店、結算 | 實機跑完一整輪 |
| M6 GUI | GPT mockup → 使用者確認 → pywebview 實作、Toast 通知 | 使用者驗收 |

M3、M6 設計稿可與 M1/M2 平行。
