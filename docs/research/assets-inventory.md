# 範本素材盤點（AALC / LALC）

2026-12-02，Explore agent 只讀盤點；用途分類依資料夾名推斷，未逐張確認。

## AALC（`assets/images`，518 張 PNG；另有 `assets/app/theme_packs` 92 張、`assets/app/sinner` 40 張）

- 基準解析度：**2560×1440 全螢幕**（`assets/doc/zh/image_recognition.md:74`；`tasks/battle/enemy_skill_detector.py:225` 以 `width/2560` 縮放）。換到 1920×1080 基準＝ ×0.75
- 鏡牢相關 333 張：商店 162、road_to_mir 61、road_in_mir 47、select_init 33、結算 20、theme_pack UI 6、其他 4
- 戰鬥 45、事件 32、首頁／導覽 20、通用彈窗 19、選隊 16、休息 4（在商店內）
- 其他功能 49：腦啡肽 17、pass 13、Luxcavation 12、信箱 7
- 語言：`share` 383 張語言無關；`en` 68；`zh_cn` 67；**無繁中**
- EGO 飾品：無完整圖示庫，只有情境槽位圖約 120 張（開局 31、強化 30、合成結果 31…）
- 主題包圖示：`assets/app/theme_packs` 92 張（英文書名檔名），需對照遊戲實際清單

## LALC（`packaging/default-resources.zip`）

- 854 張 PNG 皆 < 400 px、多為 hash 檔名，無全螢幕圖；程式基準 1280×720（`src/lalc/application.py:602-607`）
- EGO 飾品引用 437 筆（293 個名稱，`mirror/gift/<關鍵字>/<名稱>`），但圖片對應不明
- 無可辨識的戰鬥／選隊／事件／商店／結算／地圖範本 → **不建議直接沿用**

## 對 limbus-auto 的結論

- 英文第一版：AALC `default/en` 65 張＋`default/share` 347 張可涵蓋大部分鏡牢流程，縮放 ×0.75 換算
- 繁中版文字範本需重截；LALC 只當飾品名稱清單參考
- 授權：AGPL-3.0，repo 保持 private，來源記在 `NOTICE.md`
