# NOTICE

本專案（limbus-auto）以 AGPL-3.0 授權（見 `LICENSE`）。repo 為 private。

## 第三方素材與資料來源

### AhabAssistantLimbusCompany（AALC）
- 專案：KIYI671/AhabAssistantLimbusCompany
- URL：https://github.com/KIYI671/AhabAssistantLimbusCompany
- 授權：AGPL-3.0
- 取用 commit：`ad2700b3db1dc1ca401775781a69dbfcc0f39e42`
- 用途：`resources/templates/` 的範本圖片取自其 `assets/images/default/{share,en}`，經 `tools/import_aalc_assets.py`
  依 2560x1440 -> 1920x1080（x0.75）縮放、裁切黑幕後匯入；`tests/fixtures/screens/aalc/` 為其全螢幕黑幕圖的縮放版。
  每個範本的來源路徑記錄於 `resources/templates/manifest.json`。
- 僅參考其素材用途與搜尋區域，未複製其程式碼。

### Limbus Company Wiki（wiki.gg）
- 內容（EGO 飾品、事件、主題包等資料與圖示，經 catalog 同步取得）：CC BY-SA 4.0
- https://limbuscompany.wiki.gg/

### 遊戲圖像
- 《Limbus Company》遊戲內的圖像、文字、介面與角色版權屬 Project Moon 所有。
  本專案的範本與測試截圖僅供個人自動化輔助與離線測試使用。
