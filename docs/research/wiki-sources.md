# Limbus Company 社群資料來源調查（鏡牢自動化資料庫用）

調查日期：2026-12-02。「已驗證」＝我實際打過該 URL／API 並看到回傳內容；「未驗證」＝僅來自搜尋結果摘要。

## 0. 結論速覽

| 需求 | 最佳來源 | 結論 |
|---|---|---|
| 事件選項／判定／結果 | 英文 wiki.gg（Abnormality 頁內 `{{AbEvent}}`/`{{SkillCheck}}`） | 有，結構化，約 191 頁用到；**無「推薦選項」欄**，只有零星 `desc` 註記 |
| EGO 飾品 | wiki.gg `Module:EgoGift/data`（Lua 資料表） | 967 筆（含 +、++ 升級版），有 sin、tier、cost、keyword category、升級；融合表另有頁 |
| 主題包 | wiki.gg `List of Floor Themes` 等 | 有清單、樓層、Boss、專屬飾品 |
| 程式取用 | wiki.gg MediaWiki API `api.php` | 可用（已驗證）；**沒有 Cargo／SMW**，要用 `action=parse`/`revisions` 抓 wikitext 或 Lua 模組 |
| 繁中名稱 | 找不到現成 TC 對照表 | 只有簡中（BWIKI、LLC_Release CN）、韓文（wiki.gg `krtitle`）。TC 建議自遊戲客戶端本地化資源取得 |

## 1. Wiki 與資料來源一覽

### 1.1 Limbus Company Wiki（wiki.gg）——首選
- URL：https://limbuscompany.wiki.gg/
- 最近編輯：2026-12-02T01:18Z（已驗證，recentchanges）。`Module:EgoGift/data` 最後改 2026-12-01T03:55Z；`Mirror Dungeon` 頁 2026-11-18；已涵蓋 Season 8: PUNCTUM、Walpurgisnacht 10、Intervallo VII-2、Mirror of Sisyphe（目前 MD）等（已驗證）。
- 授權：CC BY-SA 4.0（已驗證，siteinfo `rightsinfo`）。使用須標示來源並以相同授權散布衍生資料；**遊戲圖示與文字版權屬 Project Moon**，建議不要重新散布圖片，只存 URL 或執行時取得。
- MediaWiki 1.43.6，擴充含 Scribunto、DynamicPageList3、ParserFunctions 等；**無 Cargo、無 SMW**（`action=cargotables` 回 badvalue，已驗證）。
- 語言：僅英文（wikiid `limbuscompany_en`）。

### 1.2 BWIKI（哔哩哔哩）簡中
- URL：https://wiki.biligame.com/limbuscompany/ ；MediaWiki 1.37，`api.php` 可回應（已驗證）。
- 鏡牢事件選項大全：`镜像地牢1事件选项大全`（更新 2023-07-19）、`镜像地牢2事件选项大全`（2023-08-06）——**僅 MD1/MD2，已過時**（頁面內容未驗證，來自搜尋摘要）。
- 授權：未確認，視為非自由授權，不建議直接複製。

### 1.3 wikiwiki.jp（日文）
- https://wikiwiki.jp/lcbwiki/ （HTTP 200，已驗證可連）；有「鏡ダンジョン/イベント/イベント詳細」頁（搜尋結果，內容與更新度未驗證）。授權未確認。

### 1.4 namu.wiki（韓文）
- 對 curl 回 403（Cloudflare），未驗證；不建議自動抓取。

### 1.5 其他（皆未深入驗證）
- 英文攻略站：raiderking.com、gameplay.tips、kosgames.com 的「Mirror Dungeon Event Guide」，約 70 個事件，文章式、可能過時。
- Google Sheet：搜尋只找到 Team Builder／Collection Tracker，**沒有找到鏡牢事件專用試算表**。
- 萌娘百科 zh.moegirl.org.cn 有遊戲條目，偏概述。

### 1.6 GitHub 專案（資料／本地化）
| Repo | 內容 | 更新 | 授權 | 驗證 |
|---|---|---|---|---|
| LocalizeLimbusCompany/LLC_Release | 中文化文本 JSON，目錄 `CN/ EN/ JP/ KR/`（**無 TC**），含 `AbEvents*.json`、`ActionEvents*.json`、`EGOgift_MirrorDungeon*.json`、`MirrorDungeonTheme-1.json` 等，檔名與遊戲內部一致 | 最後 commit 2025-04-03（偏舊） | MIT | 已驗證目錄與 CN/AbEvents_Mirror.json 內容 |
| LocalizeLimbusCompany/LocalizeLimbusCompany | 簡中語言包主 repo | 2026-11-28 | NOASSERTION | 僅看 metadata |
| phrimm136/dante-planner | Dante Planner：靜態 JSON（`IDSpecList`、`EGoGiftSpecList`、EN/JP/KR/CN `EGOGiftList`）+ webp 圖，放 Cloudflare R2；見 `docs/Data Structure.md` | 2026-12-01 | NOASSERTION（需看 LICENSE） | 已驗證 docs；R2 公開 URL 未找到 |
| HSLix/LixAssistantLimbusCompany（LALC） | PC 端鏡牢自動化小助手，1343 星 | 2026-12-01 | AGPL-3.0 | 已驗證 repo 結構；同類專案參考（注意 AGPL） |
| sairaisaika/MaaLCB | MaaFramework 的 LCB 自動化，`assets/interface.json`、`i18n` | 2026-12-02 | AGPL-3.0 | 已驗證結構 |
| romannumeral7/limbus-mde-helper | MD Extreme F1-F15 桌面 Overlay | 2026-12-01 | 未知 | 僅 metadata |

## 2. 鏡牢事件（Abnormality events）

- 資料位置：各 Abnormality 頁內的 `{{AbEvent}}` → `{{Choice}}` → `{{SkillCheck}}`。範例 https://limbuscompany.wiki.gg/wiki/Time_Duck （已驗證）。
- 欄位（實測 Time Duck）：事件劇情 `story`；每個 choice 有 `choice`（選項文字）、可選 `desc`（如「Sloth & Envy Advantage check. Pass to gain a Sinking E.G.O Gift」）；SkillCheck 有 `sin1`/`sin2`（判定罪孽屬性）、`adv`/`disadv`（有利／不利門檻，如 11／22）、`passtext`/`passresult`、`failtext`/`failresult`；獎勵飾品以 `{{StatCon|giftsloth|Melted Spring}}` 標示。頁首 `{{AbnoInfo}}` 有 `name`、`krtitle`（韓文名）、`ego`、`egogift`、`location`（所屬 MD，如 Mirror of the Lake）。
- 數量：`insource:"AbEvent"` 搜到 191 頁（已驗證 searchinfo.totalhits）。
- 覆蓋：wiki 活躍，MD 頁寫到 Mirror of Sisyphe（目前版本）。但各事件頁完整度不一，建置後需抽查。
- **沒有「推薦選項」欄位**；要推薦需自行推導（判定 sin 與隊伍 sin 的交集、`failresult` 懲罰輕重、是否給飾品），或找攻略站人工標註。
- 名稱對照：wiki 只有英文＋韓文（`krtitle`）。簡中見 LLC_Release `CN/AbEvents*.json`（以數字 id 例如 90100201 為鍵，需另行與英文對 id）。
- 注意：`Category:Mirror Dungeon Events`（114 頁）其實是 Theme Pack 頁，不是事件；事件要靠 `AbEvent` 模板搜尋。

## 3. EGO 飾品（E.G.O Gifts）

- 清單頁：https://limbuscompany.wiki.gg/wiki/List_of_E.G.O_Gifts
- **結構化資料（最推薦）**：`Module:EgoGift/data`，最後更新 2026-12-01（已驗證）。
  - 欄位：`name`、`desc`（含 `{{StatusEffect|Burn|d}}` 等 wikitext）、`sin`、`tier`（I／II／III／IV／V／EX）、`cost`（商店價）、`category`（關鍵字）、`upgrade`、`imgname`。
  - 規模：967 條（「X」「X+」「X++」各算一條）；`category` 分布：Bleed 93、Sinking 77、Charge 76、Tremor 75、Burn 64、Rupture 62、Poise 59、Slash 46、Blunt 39、Pierce 32（含 Charge、Tremor、Bleed，已驗證）。無 category 者為無關鍵字飾品。
  - 註解按來源分段（如 `Intervallo VII - 2 / Mnestic Experience`、`Walpurgisnacht No. 10`、`Episode Arknights`），可推取得來源／賽季。
- 融合：https://limbuscompany.wiki.gg/wiki/List_of_E.G.O_Gifts/Fusion 有完整融合配方表（材料 → 結果，依關鍵字分組，已驗證）；`/Enhance`（強化）、`/Story_Dungeons`、`/Unobtainable`、`/Unused` 皆存在（頁名已驗證）。
- 取得途徑：事件獎勵、主題包專屬、Boss／商店、融合。wiki 無單一欄位，需整合 `AbnoInfo.egogift`、Theme Pack 頁 `Unique Gifts`、模組註解。
- 圖示：檔名不統一，例 `File:Melted_Spring_Gift.png`，實際 URL `https://limbuscompany.wiki.gg/images/Melted_Spring_Gift.png`（已驗證，`prop=imageinfo`）；`Category:E.G.O Gifts` 有 555 個檔案，可批次取 URL。
- 另一管道：LLC_Release `EGOgift_MirrorDungeon*.json`（名稱／描述 CN/EN/JP/KR，以 id 為鍵）；dante-planner 的 EGoGiftSpecList（有 id、關鍵字，圖為 webp）。

## 4. 主題包（Theme Packs）

- https://limbuscompany.wiki.gg/wiki/Theme_Packs （2026-05 更新）與 https://limbuscompany.wiki.gg/wiki/List_of_Floor_Themes（49 KB wikitext，已驗證）。
- 欄位：包名、出現樓層（Normal／Hard 各自，如 `1F-2F`）、樓層長度（nodes 數）、可能 Boss（EnBox id）、專屬飾品（MiniGiftTT）。依 Canto／Intervallo／Walpurgis／Sin 等分組。
- 數量：Normal 55、Hard 102、Extreme 24（Category 計數，已驗證）；每包有獨立頁（`Category:Floor Theme Pack Pages`，128 項）。
- `Theme Packs` 頁說明：主題包決定該層可遇到的敵人、Boss、事件與飾品；並有 MD 節點類型表（Normal／Risky／Focused／Abnormality Focused／Boss）。
- `Module:DungeonBox/data`、`Module:EnBox/data` 存在（可能含 Boss／敵人資料，內容未驗證）。
- 每包「可出現哪些事件」是否逐包列出，未驗證，需抽查單包頁（如 The Forgotten Theme Pack）。

## 5. 取用方式（已驗證的實際 URL）

Base：`https://limbuscompany.wiki.gg/api.php`（需帶非空 User-Agent；請限速）

```
# 站台資訊／授權
/api.php?action=query&meta=siteinfo&siprop=general|rightsinfo&format=json          # 已驗證
# 取 wikitext
/api.php?action=parse&page=Time%20Duck&prop=wikitext&format=json                   # 已驗證
# 整份 Lua 資料（飾品，約 459 KB）
/api.php?action=query&prop=revisions&rvprop=content|timestamp&rvslots=main&titles=Module:EgoGift/data&format=json   # 已驗證
# 分類成員
/api.php?action=query&list=categorymembers&cmtitle=Category:Normal%20Mode%20Theme%20Packs&cmlimit=500&format=json    # 已驗證
# 找所有含事件的頁
/api.php?action=query&list=search&srsearch=insource:%22AbEvent%22&srlimit=500&format=json   # 已驗證 totalhits=191，用 sroffset 分頁
# 圖片實際網址
/api.php?action=query&titles=File:Melted_Spring_Gift.png&prop=imageinfo&iiprop=url&format=json   # 已驗證
# 模組命名空間頁清單
/api.php?action=query&list=allpages&apnamespace=828&aplimit=500&format=json         # 已驗證
```

- 無 Cargo/SMW：不能 SQL 式查詢；批次 `parse`/`revisions` 取 wikitext，自行解析 `{{AbEvent}}`/`{{SkillCheck}}`（語法規律，可用 mwparserfromhell 或正則）。也可 `action=parse&prop=text` 取渲染後 HTML。
- Lua 模組資料（`Module:*/data`）最乾淨，可直接解析 Lua 表。
- DumpsOnDemand 擴充存在（可能可取完整 dump，未驗證）。
- GitHub raw 範例：`https://raw.githubusercontent.com/LocalizeLimbusCompany/LLC_Release/main/CN/AbEvents_Mirror.json`（已驗證，200）。

## 6. 繁體中文官方名稱

- **沒有找到社群整理的 TC 對照表**（繁中搜尋只得到簡中 BWIKI 與 games.gg 概述頁）。
- 可得的非英文名稱：韓文（wiki.gg `krtitle`、LLC_Release `KR/`、dante-planner `KR/`）、簡中（LLC_Release `CN/`、BWIKI；為社群漢化，與官方簡中不一定一致）、日文（`JP/`）。
- 建議：TC 官方名稱由遊戲客戶端本地化資源取得（內部 id 為鍵，如 90100201），以 id 當橋梁對上 wiki／LLC_Release。需使用者本機安裝遊戲，且涉及資源讀取，未實測，需另評估 ToS。
- 替代：自動化只需辨識畫面時，用 OCR／圖像模板配對 TC 畫面，再映射到英文名／id。

## 7. 建議的資料庫建置策略

1. 飾品：解析 `Module:EgoGift/data`（keyword/tier/sin/cost/upgrade）＋ `/Fusion` 頁的融合配方。
2. 事件：`insource:"AbEvent"` 列頁 → `parse` wikitext → 解析 `AbEvent/Choice/SkillCheck`；推薦選項自行計算。
3. 主題包：解析 `List of Floor Themes` ＋各包頁。
4. 多語名稱：以 LLC_Release 的 id 補簡中／韓文／日文；TC 另取。LLC_Release 最後更新 2025-04，較新內容缺漏。
5. 授權：wiki 資料 CC BY-SA 4.0，需署名並同授權；圖示／遊戲文字版權屬 Project Moon，勿重新散布。
6. 定期重抓：以 `recentchanges` 或 revision timestamp 增量更新。
