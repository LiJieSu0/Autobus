# LALC（LixAssistantLimbusCompany）研究報告

- 研究日期：2026-12-02；版本：框架 6.0.5（pyproject.toml:3），預設資源包匯出時間 20261201T130332Z
- 授權：AGPL-3.0。**只參考設計，不複製程式碼**（本報告只引用常數名與設計想法）
- 方法：只讀不執行。框架原始碼為 `src/lalc/*.py`；**鏡牢等工作流不在原始碼裡**，而在 `packaging/default-resources.zip`（43 MB，`lalc-sharing` 格式）。本報告已把它解開只讀分析。

## 0. 先講結論（對我們最重要的 8 點）

1. **6.x 是「通用框架 + 工作流資源包」架構**：框架只提供截圖／輸入／OCR／比對／恢復的 Trusted Actions；遊戲邏輯（Python 原始碼，由 AI Agent 協助撰寫）全在資源包 `objects/0/components/<sha256>.py`，manifest 為 `objects/0/manifests/9f3c283f-…json`（120 個 component、12 條 recovery rule）。
2. **功能面其實很窄**：只有 EXP 採光、Thread 採光、鏡牢三個任務 + 體力轉換 + 斷線／彈窗恢復。**沒有**日常、領獎、任務、通行證領取；困難鏡牢 FAQ 明說 6.0.0 不支援（docs/faq.md:25），但設定頁已有 difficulty 欄位。擴張清單別指望它。
3. **視窗固定 1280x720**：啟動時強制 `resize_client(1280, 720)`（application.py:602-603），模板全部「原尺寸 matchTemplate」，不做多尺度。**這與我們「視窗大小不固定」的條件衝突**，必須自己設計縮放層（見 §6）。
4. **截圖 = PrintWindow（flag 0x3）**，要求視窗在前景且無遮擋；**輸入 = SendInput 前景模擬**（鍵盤 esc/p/enter 三鍵白名單；滑鼠點擊／拖曳用「合成觸控 Pointer」）。**不支援背景操作**。
5. **辨識 = OpenCV TM_SQDIFF_NORMED 模板 + SIFT 特徵 + RapidOCR（PP-OCRv6 small, ONNX）**。多語言靠「同一邏輯名下掛 en/zh 兩張模板」+「OCR 關鍵字中英並列」。
6. **鏡牢是「每輪截圖 → 一次整屏 OCR → 依優先序判定情境 → 只做一個動作 → 重新觀察」的輪詢狀態機**（task.mirror.py:960 起的大迴圈 + `_pick`），不是線性腳本。同一分支連續第 4 次命中即報錯（防卡死）。
7. **戰鬥就是 P + Enter**（step.battle_select_winrate.py；知識庫也寫明）；與我們的需求一致。
8. **打輸處理與我們需求相反**：預設選「Accept results」，結算依 `reward_rules`（勝利→領、失敗／未知→放棄）；且**沒有外部通知**（只有 GUI 內浮層）。我們的「打輸停下 + 一律領取」要自己做。

---

## 1. 完整功能清單

> 資料來源：`plan.py:6`（SUPPORTED_TASK_IDS = exp/thread/mirror）、manifest components 清單、設定頁 `objects/944~947/page.py`。

### 1.1 任務（Dashboard 可勾選，可設執行次數）

| 任務 | 做到什麼程度 | 設定選項 |
|---|---|---|
| **exp 經驗採光**（task.exp） | 從採光頁進入關卡 → 選隊 → 戰鬥(P+Enter) → 事件節點 → 結算，單向推進到結算；戰敗則跳過剩餘次數（plan.py 迴圈 `output.result == "defeat"` break） | 次數（Dashboard）、使用隊伍 `exp_team`（1~40，`luxcavation.settings` 頁 objects/945） |
| **thread 紡錘採光**（task.thread） | 同上，另有 `step.thread_enter_highest_level` 進最高層 | 次數、`thread_team` |
| **mirror 鏡牢**（task.mirror，1378 行） | 完整一場：進場→選隊→星光→開局飾品→主題包→逐層（寻路/戰鬥/事件/商店/獎勵卡/樓層飾品）→結算→領獎→隊伍輪替。細節見 §3 | 次數；隊伍順序（40 隊輪替）、星光強化、結算規則、商店設定、飾品偏好、主題包偏好、楼層 debuff 規避、寻路權重、難度（見 §3.12） |
| **體力轉換**（sub_workflow.stamina_convert，鏡牢進場前自動觸發） | 主畫面 OCR 體力「當前/上限」，比例 > 0.7（OVERFLOW_THRESHOLD，step.check_stamina_overflow.py:16）且腦啡肽模組 < 999 時，開 Charge Enkephalin 彈窗 → 點「»」取最大 → 確認 → esc。每場只嘗試一次（`stamina_convert_attempted`） | 無（閾值寫死） |
| **開局檢查**（task.check_game_ready） | Run 開始先確認離開標題畫面（點螢幕中央） | 無 |
| **離開採光頁**（task.leave_luxcavation） | EXP/Thread 之後接鏡牢時，先退回主畫面 | 無 |

### 1.2 框架級功能（非遊戲邏輯）

- **遊戲管理**：Steam 偵測安裝（APP_ID 1973530，game_version.py:20）、啟動／重啟（先正常關閉 5s、再強殺 5s、啟動等待 180s，game_restart.py:13-15）、`optimize_limbus_network`（受使用者授權的網路優選，limbus_network.py）。
- **暫停／接管**：Ctrl+Alt+P 全域暫停；偵測物理鍵鼠活動自動讓出控制，閒置 N 秒（預設 5s，GUI 可設 1–120）後自動恢復；失焦會等閒置後重新置前（docs/user-guide.md）。
- **Run 日誌**：每步截圖證據、失敗截圖（可 AVIF）、可匯出／匯入（每卷 <20MB）、ledger 健康統計（ledger.py）。
- **資源包 sharing**：匯入／匯出 workflow、assets、頁面、skills、頁面設定（含分組分享：飾品配置／主題包／星光／楼层 DEBUFF／商店／難度，objects/946/page.py:67-85）。
- **App 內更新**：GitHub Release + MirrorChyan CDK，資源包可獨立更新。
- **AI 修復（可選）**：卡住且工作流自救失敗時，才呼叫 Agent（pi + DeepSeek/llama.cpp）修 workflow；正常執行不呼叫模型。含 Developer 面板（對話開發 workflow／頁面）、MCP server（mcp_server.py、remote_mcp.py）。
- **GUI 語言**：zh_CN / en_US / 跟隨系統（i18n.py）。**遊戲語言**：英文優先、零協會簡中次之。

### 1.3 沒有的功能（確認過 manifest 與頁面）

日常任務、每日／每週領獎、通行證領取、郵件、主介面商店購買、困難鏡牢實跑、Exp/Thread 以外的副本、通知推送（Discord/Email/Webhook）、排程。

---

## 2. 架構

### 2.1 模組分層

```
GUI (gui.py / developer_gui.py / run_log_gui.py / sharing_gui.py …)  PySide6 + QFluentWidgets
   └ ApplicationService (application.py:54)  單例服務、執行緒、Run 生命週期
        └ WorkflowExecutor (runtime.py)  呼叫 Component、恢復、Agent 介入、Trace/Ledger
             ├ Trusted Actions (actions.py)  observe.* / control.* / page_resource（白名單註冊）
             │    ├ FocusedAutomationSession (focused.py)  單一目標視窗 + 當前幀
             │    ├ InputSession (control.py) + WindowsInputBackend (windows_input.py)
             │    └ recognition.py / feature_matching.py / ocr.py / assets.py
             └ 載入 Manifest (manifest.py)  AST 驗證 + 角色檢查
Manifest = plan → task → sub_workflow → step（+ recovery_rule）
```

- **五種 Component 角色**（runtime.py:97-112 裝飾器 `@automation_plan/@task_workflow/@sub_workflow/@step`，+ recovery_rule detect/recover）。
- **權限矩陣** `ACTION_ACCESS`（actions.py:17-26）：plan 只能讀頁面資源；task/sub_workflow 只能 observe；**只有 step 與 recovery.recover 能 control（輸入）**。這是很乾淨的「決策不能直接動手」約束。
- 觀察與動作分離：`ctx.action("observe.xxx")` vs `ctx.call("step.xxx")`（step 才輸入）；`ctx.condition(...)` 是不改狀態的判定。
- 狀態放 `RunState.settings`（dict），鏡牢「本場」記錄放 `mirror.runtime`，`plan` 每場開始前 `_reset_mirror_run_state` 統一復位（plan.py:61；復位表 plan.py:50）。

### 2.2 任務／狀態機組織

- plan.py：`task_repetitions` 決定 exp/thread/mirror 各跑幾次；順序固定 exp → thread → mirror；任一 task failure 或 `result == defeat` 就 break 該任務剩餘次數。
- task.mirror：`for round in range(MAX_ROUNDS=999)`（task.mirror.py:570、960）每輪：
  1. `observe.capture_screen` → **整屏 OCR 一次**（`_screen_items`），所有區域文字判據用 `_text_in(items, region)` 從這份結果裡過濾，不再對同一幀重複 OCR（task.mirror.py:238、約 1000）。
  2. 高優先級攔截（直接 `raise ExecutionFailure` 交恢復規則）：Server Error、伺服器維護、Cannot operate the game、標題畫面。
  3. 正常過渡（Connecting / Now Loading / Combat Tips）→ `step.wait_normal_transition`（最多 30s，不輸入）。
  4. `_pick(...)`（task.mirror.py:355）依**寫死的優先序**判定情境，回傳 (情境名, 依據字串)：weekly_reset → gift_get → shop_skill → shop(keyword refresh) → shop_info → shop_fuse → star/star_confirm → gift_search → floor_gift → gift → themepack → reward_card → path → event → prepare → battle → rewards_acquired → pass_level_up → exploration_complete → victory → unknown。（順序依我讀 `_pick` 前半與分派區整理，個別項目的相對位置可能略有出入。）
  5. 依情境呼叫**一個** sub_workflow / step，回到迴圈頂端重截圖（不沿用舊幀座標）。
- **分支連續命中限制** `hit()`（task.mirror.py:952）：同分支連續第 4 次 → `ExecutionFailure("workflow_branch_limit")`；另有總輪數上限（task.mirror.py:1378）。「A→等待→A」的最後一個 A 重新計 1。
- 通用規範寫成 skill 文件：`src/lalc/skills/workflow-conventions/references/dispatch-and-wait.md`（每輪重截圖；順序：已確認錯誤彈窗 → 通用等待 → 業務分支 → 未知畫面只短等不輸入；成功必須有任務級證據，不重放不可安全重複的輸入）。

### 2.3 截圖（API）

- `PrintWindow(hwnd, hdc, 0x3)` 抓**客戶區**成 32 位 DIB（BGRA），轉 BGR numpy（focused.py:612-638；recognition.py `client_image`）。
- 視窗識別：標題 `LimbusCompany` + class `UnityWndClass` + 進程 `limbuscompany.exe`，必須恰好 1 個（focused.py:251-256、384-397）。
- 截圖前後都核驗：視窗有效／可見／非最小化／**在前景**、客戶區尺寸未變、進程未變；任一失敗丟棄舊幀（focused.py:64-90）。截圖前把游標「停放」到視窗外避免 hover 影響，最多重試 3 次（focused.py `_capture`）。
- Per-Monitor DPI awareness 為必要條件（focused.py:342-354）。
- 不使用 mss/dxcam/Graphics Capture；PrintWindow 路線下**遮擋或最小化會壞**。

### 2.4 輸入（是否支援背景）

- **不支援背景**。要求前景；失焦時等待閒置再 `SetForegroundWindow` 重新置前（focused.py:515、586）。
- 鍵盤：`SendInput` 虛擬鍵，**白名單只有 esc / p / enter**（control.py:157、actions.py:380）。
- 滑鼠：click／drag 走 **合成觸控（Pointer Touch Injection，pointerType=2）**（windows_input.py:493-515；control.py:615 `_touch`），以 down/move/up 實作；滾輪另有 `SendInput`（windows_input.py:482-490）。好處是不搬動使用者游標；代價是遊戲必須接受 touch。
- 所有注入帶 `INPUT_EXTRA_INFO = 0x4C414C43` 標記（windows_input.py:21），低階 hook 靠它區分「自己注入」與「使用者物理輸入」以偵測接管（control.py PhysicalInputMonitor）。
- 動作粒度：每個 step 通常「複查入口條件 → 最多一個動作 → 固定等待 → 返回」，是否成功由上層用新幀判定。

### 2.5 影像辨識

| 手段 | 實作 | 閾值／參數 |
|---|---|---|
| 模板比對 | `cv2.matchTemplate(TM_SQDIFF_NORMED)`，score = 1-error，**原尺寸**，多模板合併後 NMS（IoU 0.5）（recognition.py:66-68、actions.py:105） | 預設 0.9；彈窗標題橫幅 0.85（GIFT_GET_THRESHOLD）；成功率標籤 0.8（PASS_TIER_THRESHOLD）；節點圖示 0.9 |
| 特徵比對 | `cv2.SIFT_create` + BFMatcher knn(ratio 0.75) + `findHomography(RANSAC)`，3 倍放大＋CLAHE，min_inliers 6、min_inlier_ratio 0.4、scale 0.5~2.0（feature_matching.py:120-141；actions.py:176） | 用在會縮放／變形的目標：火車頭 `mirror/train_head`、事件／商店節點 |
| OCR | RapidOCR 3.10 + onnxruntime，模型 `PP-OCRv6_det_small / rec_small`（雜湊鎖定，ocr.py:16-17），線程上限 8、串行推理；單幀約 1 秒（ocr.py 註解實測） | 回傳文字、分數、框、中心點；`min_score`；det 參數可覆蓋。**不支援韓文** |
| 文字正規化 | `normalize_match_text`：NFKD + casefold + 只留字母數字（含中文）（ocr.py:23-31） | 所有關鍵字比對（如 `egogiftsearch`、`explorationcomplete`）都用正規化後字串 |
| 區域限定 | 幾乎所有判據都帶 `region`（1280x720 座標），降低誤判與耗時 | — |

### 2.6 多解析度與多語言

- **多解析度：不處理**——強制 1280x720。task.mirror 只有一個 `_scaled(meta, region)`（task.mirror.py:293）把區域按客戶區比例縮放，但模板本身不縮放；其他 sub_workflow 區域常數都寫死 1280x720。
- **多語言（en／zh_CN）**：
  - 素材層：同一邏輯名（如 `battle/defeat`）目錄下放多張圖，`asset-tag.json` 以 `{sha256: ["en"]|["zh"]}` 標語言（資源包內 en 62 張、zh 17 張）；`match_asset` 預設嘗試全部模板，可用 `priority_tags` 優先某語言（actions.py:105）。
  - 文字層：關鍵字元組中英並列，如 `CANNOT_OPERATE_KEYWORDS = ("cannotoperatethegame","游戏无法运行","即将关闭游戏")`（task.mirror.py 常數區）、`EXPLORATION_TITLE_KEYWORDS_ZH`、`FUSE_POPUP_TITLE_KEYWORDS_ZH`。
  - 飾品／主題包名稱：`mirror/gift/_names/<locale>` 別名表，素材目錄名＝主名、各語言名是別名（step.mirror_shop_gift_pick docstring；`_shop_locale` task.mirror.py:270 以商店標題／頁籤判語言）。
  - **缺點**：中文支援是後補的（大量「Run NNN 現場」註解記錄「中文介面不命中英文模板」），英文與中文判據分散在各檔案。

### 2.7 資源圖片組織

- 共享素材庫「邏輯名」= 斜線路徑，例如 `mirror/node/shop`、`battle/win_rate_selected`；實體為 `<邏輯名>/<sha256>.png` + `asset-tag.json`（語言／用途標籤）。
- 資源包統計：943 個 asset 邏輯名；`mirror/gift` 730（流派/名字）、`mirror/theme_pack` 113、`mirror/shop` 15、`mirror/gift_keyword_icon` 11、`mirror/node` 7，其餘為 battle／event／drive／luxcavation／popup／restart 等 UI 模板。
- **自維護素材（亮點）**：遇到沒收錄的飾品／主題包，工作流自己點詳情、OCR 標題、`observe.stage_asset_crop` 裁圖並 `save_asset_crop` 存成 `mirror/theme_pack/<名字>`／`mirror/gift/<流派>/<名字>`（sub_workflow.mirror_theme_pack.py docstring 第 3 點；sub_workflow.mirror_sell_gift_maintain.py）。設定頁的列表又完全由素材庫目錄派生，所以「玩幾場設定頁就補齊」（docs/faq.md:17）。
- Manifest 內容定址：component 以 `sha256:` 引用，已發布 manifest 不可變（AGENTS.md）。

---

## 3. 鏡牢流程細節

> 以下檔名為 manifest 邏輯名，原始碼在資源包 `objects/0/components/<sha>.py`；我解開後以 `scratchpad/research/res/named/<邏輯名>.py` 對照（見附錄 A）。行號以該檔為準。

### 3.1 進場（sub_workflow.mirror_enter、step.mirror_open_entry、step.mirror_enter_from_drive）
- 從主畫面經 **Drive**（`main_navigate/drive`）→ 鏡牢入口頁（`mirror/entry`）→ 處理中央彈窗（Dungeon Progress、下載公告、每週重置 `step.mirror_weekly_reset_cancel`：只點 Cancel 留在當前探索，Confirm 會離開探索）。
- 進場前先判斷體力（§1.1），每場一次。
- 可從「進行中的鏡牢」續跑：入口可能直接落在結算頁／商店頁／楼層飾品頁／寻路頁，`mirror_enter` 都認得並交回 task.mirror 分派（mirror_enter.py 註解 Run 490/642/660）。

### 3.2 選隊（step.select_team_by_index、sub_workflow.team_list_drag_top、step.mirror_confirm_team）
- 隊伍序號來自頁面資源 `team_order.teams`（鏡牢設定頁，唯一來源）的**第一支**；每場領獎後 `step.mirror_team_rotate` 把順序真實輪替一格寫回。
- 流程分兩輪：先把左側 TEAMS 列表**拖曳拉回頂端**（連拖＋每次 OCR 驗證）→ 依序號點列表行 → 下一輪再 Confirm（`entry_team_clicked` 旗標，task.mirror.py:1094-1134）。
- 隊伍頁判定：`mirror/team_select` 模板（英文 Starlight Bonus），中文用「星芒奖励」OCR 兜底。
- 戰前準備頁（`prepare`，判據：右下 `Clear Selection` 模板或中文「重置选择」）→ `step.select_team_sinners` 依隊伍配置重排出戰順序 → `step.confirm_team_battle`（task.mirror.py:1333-1344）。

### 3.3 星光（Grace of Stars；step.mirror_star_bonus）
- 設定頁「星光強化」：10 張卡（star_of_the_beginning、cumulating_starcloud、…，objects/946/page.py:291+），每張有**檔位（x=0 / + / ++）**與**啟用勾選**兩維度（page.py:285-288）。
- 工作流依設定逐張點檔位按鈕、再點卡面，最後按 Enter；彈窗「Select Grace of Stars / 要选择此效果吗」以**固定座標**點一次 Confirm。`star_configured` 旗標防重入重複消耗星光。

### 3.4 開局飾品（sub_workflow.mirror_gift_select；step.mirror_gift_open_category / mirror_gift_pick / mirror_gift_submit / mirror_gift_search_refuse）
- 設定在**每個隊伍**的「隊伍配置頁」（`sinners.team_presets`，objects/947/page.py）：`gift_keyword`（單選流派：burn/bleed/tremor/rupture/sinking/poise/charge/slash/pierce/blunt/none，page.py:62-75）與 `gift_slot_order`（右側三格的點擊順序）。
- 流程：左側選流派 → 右側 Selected E.G.O Gift 依序點飾品 → Select 或 Refuse Gift；逐屏掃描流派清單（上限 `MAX_GIFT_SCAN_STEPS=12`）。
- 「E.G.O Gift Search / 饰品观测」頁（ActivateGiftSearch 時出現）：**完全不挑**，只點 Refuse Gift + 確認彈窗（task.mirror.py:1143-1156）。

### 3.5 選主題包（sub_workflow.mirror_theme_pack）
- 每次整組匹配前**固定等 4 秒**（MATCH_SETTLE_SECONDS，sub_workflow.mirror_theme_pack.py:64；主題包頁動畫與網路載入，刷新後同樣靠這 4 秒），再補一次 `detect_normal_transition`，Server Error 則拋錯。
- 先用 `mirror/theme_pack_detail`（放大鏡）找出頁面上的卡片，再用 `mirror/theme_pack` 整組模板（閾值 0.9）認已收錄主題包，命中中心落在相對窗口（dx -170~60、dy -40~420）才算同一張卡。
- 未收錄者：開詳情、讀標題、裁 150x240 封面存成新素材（自維護）。
- 偏好三級：`prefer` / `default` / `avoid`（設定頁 `theme_packs.preferences`），另有「優先探索未探索卡包」開關（比對 `mirror/theme_pack_new_tag` 紅標）。
- 決策：有 prefer 就選；沒有就點右上 Refresh 重擲，直到 `mirror/theme_pack_no_refresh`（灰按鈕）命中，才依 `default → avoid` 挑一張下拉；整頁都認不出則退回選最左邊。
- 同時檢查右上難度標籤 NORMAL／HARD 與設定一致，不一致點一次難度箭頭（`step.mirror_theme_difficulty`、`difficulty_switched` 每場最多一次）。

### 3.6 選路節點（sub_workflow.mirror_pathfind、step.mirror_path_select_node、probe_node、path_train_head_drag）
- 先確認寻路頁：右上三個按鈕（legend/sinners/active_effects）命中 ≥2，或中文「正在探索」OCR。
- **火車頭歸位**：SIFT 找 `mirror/train_head`，拖曳到 (140,330)±40（TARGET_*），每次拖後離目標更近 ≥10px 才續期，連續 6 次無進展才失敗（mirror_pathfind.py:49-51）；找不到火車頭時先左右平移找回各一次，仍找不到才 `page=exit`（退出鏡牢，`sub_workflow.mirror_exit`，task.mirror.py:1311-1317）。
- **節點辨識**：事件／商店用 SIFT；精英／集中遭遇用模板；一般遭遇靠上方 coin 金額圖示，異想體靠圖示（向下偏移 30px 到節點本體）；boss 偵測已下線。固定三列 x=380/630/890（容差 ±70）（step.mirror_path_select_node.py）。
- **規劃（亮點）**：七類節點權重（預設 shop 0、event 1、regular 3、elite 6、focused 9、abnormality 15、boss 15；0–99，可同分），三列加總，**越低越優先**；相鄰行（交錯線路）進入成本乘 1.5（`path_node_weights` 與 interleave，objects/946/page.py:255-279；step.mirror_path_select_node.py:68）。只點第一列第 attempt 個候選。
- 點節點 → 等彈窗（≤5 輪，每輪 1s）→ 偵測 Enter 鈕（模板 `mirror/path/enter_button` + OCR「enter／进入」雙判）→ 按 Enter。
- 保底：第一列 3 個固定點（上/中/下）每輪 `random.shuffle` 後逐個點，最多 3 輪，同行已點過者跳過（mirror_pathfind.py:56-72）。

### 3.7 戰鬥（sub_workflow.battle_till_end、step.battle_select_winrate、start_battle_until、wait_battle_end）
- 判「仍在戰鬥」素材：`battle/first_turn、select_line、win_rate、win_rate_selected、damage、pause、setting`（plan.py BATTLE_ASSETS）。
- 命中可推進素材 → `battle_select_winrate`：按 **P** 選勝率（0.5s 後驗 `win_rate_selected` 模板），沒選中就點 `battle/win_rate` 按鈕；選中後按 **Enter** 開戰。中文介面用「胜率」OCR 區域兜底並多等 1.5s（step.battle_select_winrate.py:9-16）。
- 其餘戰鬥素材 → `wait_battle_end` 等待並辨識出口：戰果頁、寻路頁、事件頁、獎勵卡頁、楼層飾品頁、載入。迴圈上限 100 輪（battle_till_end.py:26）。
- 戰後：`victory` / `defeat` 結算頁各點一次右下 Confirm（固定座標 (1147,570)），並寫入 `mirror.runtime.last_result`。
- 戰敗彈窗（Floor In Progress／Retry Stage／Accept results）：`step.mirror_battle_defeat` 只選最下面的 **Accept results**（座標 (790,441)）再 Confirm（step.mirror_battle_defeat.py:11-19）。

### 3.8 事件（sub_workflow.event，step.event_*）
- 事件類型判別：選項頁（`event/choices`）、結果頁（`event/result`）、敘述頁 SKIP（`event/skip`／`event/grey_skip`）、判定選人頁（五檔成功率標籤 `event/pass/veryhigh…verylow`，閾值 0.8）、效果選擇頁、結果頁 Continue（OCR）。
- **選項決策**：全局共用關鍵字清單（`mirror.choices` 頁，預設 `select to gain / pass to gain`；程式內建預設 `E.G.O Gift / ??? / 获得`，step.event_choice_pick.py:22）；選項文字命中關鍵字就選；選項區有滾動條時滾輪下滑找；到底沒命中則「保底清屏掃描」：滾條拖回頂部、按四個固定卡位由上而下逐點（常數 CHOICES_SLOT_YS）。
- 判定類事件不指定選哪個罪人（只依成功率標籤推進）；Enter 間隔 0.5 秒、結果頁開頭連按 3 次 Enter（資源包 AdditionalMessage）。
- 事件出口因入口而異（exp/thread 回採光頁；mirror 回寻路頁／楼層飾品頁／GIFT GET 彈窗）。

### 3.9 商店（sub_workflow.mirror_shop，1388 行；step.mirror_shop_*）
- 判定商店頁：左下三個頁籤 `Enhance/Fuse/Sell Gifts` 命中 ≥2，或左上 Shop 標題 OCR；Super Shop 一屏裝不下，滾輪下滑 20 格看第二屏。
- 購買循環：先技能替換 → 再一次 OCR 商品區分類買／不買 → **每次只買一件**就返回（購買後卡片位置會位移，舊座標會點到已買的卡，Run 487 教訓）→ 刷新決策。
- **買飾品規則**（step.mirror_shop_gift_pick docstring）：名字與圖鑑目錄名完全相等才認（差 ≤2 字元只記 warning，不糾正，MAX_NAME_EDITS=2，:103）；流派落在該隊「商店購買飾品流派」多選集合 → 買；設為「優先獲取」→ 不受流派限制照買；「優先消耗」→ **一律不買**（留給融合當耗材）；「優先購買未記錄飾品」開關（預設關）。
- **刷新決策**：Cost 高於 `shop_cost_threshold`（下限 300，預設 300，上限 99999）才刷新；剩餘未買技能＋飾品欄位 ≤ `shop_stop_gift_slots`（預設 1）就不刷。技能替換未買完用普通 Refresh；技能買完而飾品未買完則用 **Keyword Refresh**（開彈窗→依本隊流派選關鍵字→Refresh）。
- **技能替換**（step.mirror_shop_skill_replace，1341 行）：每罪人可勾 1→2、2→3、1→3（設定在隊伍頁）；每罪人本場份數用完記到 `shop_skill_exhausted`（初始 1 技能 3 個、2 技能 2 個、3 技能 1 個，plan.py:36-39）。
- **融合**（sub_workflow.mirror_shop_fuse）：開關 `shop_fuse_gifts`；耗材名單取「優先消耗」飾品；融合前／後自維護時點可選（`shop_gift_maintain_timing`）。
- **飾品自維護**（mirror_sell_gift_maintain）：開 Sell E.G.O Gift 彈窗，把沒存過的飾品依流派裁圖入素材庫；**不按彈窗裡的 Sell**（會真賣掉）。
- 其他開關：`shop_skill_replace`、`shop_buy_gifts`、`shop_fuse_gifts`（預設全開）。

### 3.10 獎勵卡、楼層飾品、到手彈窗
- **獎勵卡**（Select Encounter Reward Card；sub_workflow.mirror_reward_card、step.mirror_reward_card_pick.py:22）：「把卡片按優先級由低到高全部點一遍，最後停在最高優先」（點同一張第二次會取消，故每點位只點一次）。優先級：starlight > coin/cost > cost_and_gift_chance > gift > resource（中英文關鍵字都有）；讀不到者排最低最先點（UNKNOWN_RANK=99）；單卡文字塊寬度上限 300px 防止跨列誤合併。
- **楼層飾品**（Acquire E.G.O Gift；step.mirror_floor_gift_select）：依 `floor_gift_debuffs` 規避順序（預設 Coin Power → Clash Power → Base Power → Offense Level → Final Power → Damage Dealt → Damage Taken → Defense Level → Max HP，objects/946/page.py:238-251）**先點要規避的卡，再用後面的點擊覆蓋選擇**；最後點 Select (1116,578)（:30），Enter 確認 GET 彈窗。
- **到手彈窗**（E.G.O Gift GET!）：只用標題橫幅模板（`mirror/ego_gift_get`，en/zh 各一張），**明確不用 OCR**（OCR 曾把楼層飾品頁誤判成到手彈窗，Run 735；見 task.mirror.py 對應註解）。

### 3.11 休息／治療
- 知識庫有 `mirror-heal-sinner-page.png` 截圖，但 manifest 中**沒有專屬的休息節點邏輯**，寻路權重也沒有 rest 類節點。我沒找到治療罪人的步驟（未確認）。

### 3.12 結算（sub_workflow.mirror_reward_settlement、step.mirror_rewards_acquired、mirror_pass_level_up）與設定檔
- 分派順序（刻意如此）：**Rewards Acquired 到帳彈窗 > Pass Level Up 彈窗 > Exploration Complete 結算頁 > Victory 頁**（task.mirror.py `_pick` 註解：彈窗蓋在結算頁上，先判結算頁會誤點下層 Claim Rewards）。
- 規則 `reward_rules`（設定頁「結算」）：victory／defeat／unknown 三種條件各選 `claim`（最右 Claim）或 `give_up`（最左 Give Up Rewards）；**預設：勝利領取、失敗與未知放棄**（sub_workflow.mirror_reward_settlement.py:26,97）。
- 領獎後輪替隊伍（§3.2）。主動中止：`sub_workflow.mirror_halt`（Halt Exploration → Forfeit 確認 → Give Up Rewards）。
- **設定頁是 PySide6 Python 檔**（`PAGE_ID`、`PAGE_NAMES{zh_CN,en_US}`、`TASKS=[{id,name,show_task_count}]`），資料存「頁面設定 JSON」`settings["mirror.settings"]` 等，工作流用 `ctx.run_state.settings[PAGE_ID][KEY]` 讀。
- 鏡牢設定鍵（objects/946/page.py:64-300）：`reward_rules{victory,defeat,unknown}`、`difficulty`、`shop_cost_threshold`、`shop_stop_gift_slots`、`shop_buy_unrecorded_gifts`、`shop_skill_replace`、`shop_buy_gifts`、`shop_fuse_gifts`、`shop_gift_maintain_timing`、`shop_gifts.preferences{<邏輯名>: prefer|default|consume}`、`theme_packs.preferences{<邏輯名>: prefer|default|avoid}`、`theme_pack_prefer_unexplored`、`star_levels`、`star_selected`、`floor_gift_debuffs[]`、`path_node_weights{…}`、頁面資源 `team_order.teams[]`。
- 隊伍頁（objects/947/page.py）：40 隊 × 12 罪人順序；每隊 `gift_keyword`、`gift_slot_order`、商店購買流派多選（11 種含 general）、每罪人技能替換勾選。
- 事件頁（objects/944）：`preferred_keywords`（每行一詞純文字）。
- **注意：沒有「關鍵字權重」概念**；飾品偏好是三級列舉（prefer/default/consume）加流派白名單，不是數值權重。我們要的「充電 > 震顫 > 流血」權重需自己設計（見 §6）。

---

## 4. 錯誤處理與穩定性

| 機制 | 做法 | 出處 |
|---|---|---|
| 卡住偵測 | 同分支連續第 4 次命中 → `workflow_branch_limit`（在輸入前報錯）；另有不重置的總輪數上限 | task.mirror.py:952、1378；dispatch-and-wait.md |
| 未知畫面 | **只短等並重新觀察、不輸入**；截圖／辨識錯誤不算未知 | dispatch-and-wait.md；task.mirror.py:1374-1377 |
| 恢復規則 | 12 條 recovery_rule（popup_server_error/maintenance/cannot_operate/client_outdated/unstable_network/download_notice/new_download/could_not_load_notice/failed_login_steam、downloading、title_to_main、game_window）；detect 必須**唯一匹配**才執行 recover，歧義／零匹配交 Agent 或終止；recover 只做一次有意義推進 | manifest recovery_rules；recovery-rules.md |
| 恢復上限 | 連續恢復次數預設上限 10（`recovery_limit`，runtime.py:202），step 正常返回或 Agent 介入時清零 | runtime.py:202、578-602 |
| 彈窗互斥 | 各 recovery 規則的 detect 用 OCR 關鍵字互斥，避免「Multiple Recovery Rules matched」（Run 825/639 教訓） | recovery.title_to_main.py 註解 |
| 逾時 | 過渡等待每次最多 30 秒（不輸入、每秒重截圖）；寻路火車頭歸位重試 6 次；戰鬥 100 輪；Run 層級幾乎沒有「整體超時」，靠輪數上限 | dispatch-and-wait.md；mirror_pathfind.py:51；battle_till_end.py:26 |
| 斷線／伺服器錯誤 | 主迴圈每輪最優先偵測 Server Error／維護／Cannot operate，立即拋 ExecutionFailure 交規則（點 Retry、等維護結束再多等 1 分鐘、重啟遊戲） | task.mirror.py:960-1000 |
| 標題畫面 | 先 5 輪×1s 寬限（等重連），再最多 3 次點螢幕中央（`TITLE_START_ATTEMPTS`，task.mirror.py:918），仍不動才報錯給 title_to_main | task.mirror.py:333-352、918 |
| 遊戲崩潰／視窗消失 | `GameWindowUnavailable/GameProcessExited` → 內建 game_crash 恢復；若 manifest 登記 `RECOVERY_SCOPE="game_window"` 規則則可 `control.start_game`（預設最多等 180s） | runtime.py:419-462；recovery-rules.md |
| 使用者接管 | 物理輸入 → 釋放自己持有的輸入、等閒置 N 秒、自動恢復並**從該 step 開頭重入**；滾輪偏離目標則停止滾動重進 | control.py；user-guide.md |
| 防重複不可逆操作 | 購買先記錄「已處理」再點擊，重入不重放；`star_configured`、`shop_visited`、`stamina_convert_attempted` 等本場旗標 | step.mirror_shop_gift_pick docstring；plan.py:50 |
| 失敗證據 | 失敗步驟截圖、Run trace、可匯出日誌 | run_logs.py；README |
| AI 修復 | 規則自救失敗且滿足條件才叫 Agent 修 workflow，修復版本可重用 | docs/faq.md |

---

## 5. GUI

- **框架**：PySide6 6.11.2 + PySide6-Fluent-Widgets 1.11.3（pyproject.toml:15-17）；主視窗 `MainWindow(FluentWindow)`（gui.py:250），Mica 效果、淺／深／跟隨系統主題。
- **頁面**（gui.py:717-888 `addSubInterface`）：
  - GENERAL：**Dashboard（首頁）**——版本與更新卡、發行公告、工作流版本選擇、任務勾選＋次數（`TaskCountSpinBox`）、開始／暫停／停止；**Logs（運行記錄）**（`RunLogPage`，可展開詳情、匯出匯入）；**Data & Cleanup**；**General Settings**（Sharing 匯入匯出、Application：外觀／閒置秒數／MirrorChyan CDK／Steam 目錄／語言、User Agent 設定）。
  - WORKFLOW SETTINGS：由資源包動態載入的擴充頁——**通用事件選項、採光、隊伍配置、鏡牢**（外部 page 載入失敗會用通知浮層）。
  - 底部：作者支援、彩蛋。
  - Developer 面板：截圖／裁圖／OCR 檢視（`CapturePage`、`CropView`、`OcrView`）、模板比對頁（`RecognitionPage`）、Agent 對話修復（`RepairPage`）、遠端 MCP 頁。
- 通知：視窗級浮層 `NotificationCard`（success/warning/error/stopped，notifications.py），**不外送**。
- i18n：Qt `.ts/.qm`（`lalc_zh_CN`）+ `tr()`；設定頁用 `context.translate("中", "英")` 雙語寫法。
- 隊伍頁是**仿遊戲配隊畫面**的自訂控件（12 罪人頭像框 6 欄、技能小框）；鏡牢頁的飾品列表／主題包卡片分批延遲建立（首屏 20 行/12 張，捲到底再補），避免 730 個飾品卡死 UI（objects/946/page.py:200、218）。

---

## 6. 值得參考的優秀設計 vs 不建議學的地方

### 6.1 值得參考

1. **「觀察 → 判定 → 單一動作 → 重新觀察」的輪詢狀態機**。每輪重截圖、不沿用舊幀座標，`_pick` 以明確優先序分派（task.mirror.py:355、960；dispatch-and-wait.md）。**我們應採用，並把優先序做成資料表而非巨大 if 鏈。**
2. **一幀只 OCR 一次、區域文字從同一份結果過濾**（`_screen_items` + `_text_in`，task.mirror.py:232-253）。大幅降低 OCR 次數；我們可做成 `Frame` 物件快取（含 OCR 結果懶載入）。
3. **連續命中同分支上限 + 總輪數上限**（task.mirror.py:952），卡死時精準報出是哪個分支。
4. **權限分層**：決策層只能 observe、只有 step 能輸入（actions.py:17-26）。單人專案可簡化成「`Screen`（只讀）/ `Input`（寫）」兩個介面，但「判定不輸入」原則值得保留。
5. **每次只做一次動作並讓上層用新幀驗收；不可逆動作先記錄再執行**（商店購買每次一件、`shop_visited` 旗標）。
6. **「本場旗標」集中復位**（plan.py:50-84）：每場開始統一重置，失敗重入不重置。
7. **彈窗優先序＋遮蔽處理**：被彈窗壓暗的下層頁面特徵不再命中，所以「彈窗要先判」（Rewards Acquired > Pass Level Up > Exploration Complete；GIFT GET 先於寻路頁）。這是實戰得來的規則表，可當我們優先序起點。
8. **寻路用「節點權重 + 三列加總 + 交錯成本」**，設定直觀（0–99 分數、越低越優先）。可借來當節點選擇的設定格式。
9. **自維護素材庫**：沒收錄就自己裁圖命名收錄；設定頁由素材庫目錄派生。對「飾品／主題包有上百種」非常省人工。
10. **模板 + OCR 雙判**：模板（精準、與語言綁定）+ OCR 關鍵字（中英並列）互為兜底；判定結果附「依據字串」寫進日誌，事後好排查（`_pick` 回傳 `(scene, evidence)`）。
11. **正規化比對**（NFKD+casefold+只留字母數字，ocr.py:23）解決 OCR 斷行／連寫；名稱比對允許 ≤2 字元編輯距離但只記 warning、不自動糾正（step.mirror_shop_gift_pick.py:103）。
12. **火車頭歸位「有進展就續期」的預算**（mirror_pathfind.py:49-51）：預算用「是否更靠近」而非固定次數。
13. **接管機制**：以注入標記區分自己與使用者輸入（windows_input.py:21），使用者動滑鼠即暫停，閒置後自動恢復、從 step 開頭重入。
14. **每個閾值／座標都附現場出處（Run 編號與截圖證據）**，可追溯；我們可在程式註解或 docs 留 evidence 編號。
15. **彈窗互斥關鍵字**避免多條恢復規則同時命中（recovery.title_to_main.py）。
16. **偏好按「素材邏輯名」儲存而非顯示名**，換語言偏好不失效；設定頁支援分組分享。

### 6.2 不建議學／要避開

1. **固定 1280x720 + 原尺寸模板**（application.py:602、recognition.py:66）：不符我們「視窗大小不固定」。建議：以基準 1280x720（或 1920x1080）為座標系，**把截圖客戶區 resize 到基準尺寸再比對**（16:9、INTER_AREA），所有座標用基準座標或比例，點擊時再換算回實際像素；模板庫以基準尺寸製作。視窗非 16:9 時要裁黑邊或提示。
2. **硬編碼座標與區域散落各檔**（如 `SELECT_POINT = (1116, 578)` step.mirror_floor_gift_select.py:30、`CONFIRM_POINT=(1147,570)`、`ACCEPT_FALLBACK=(790,441)`）。建議集中成「UI 版面表」資料檔，按解析度縮放。
3. **中英文判據散在每個檔案、且是事後補的**（大量「中文介面不命中英文模板」註解）。建議從第一天起把「畫面識別規則」做成**資料驅動**（每個畫面一條規則：模板 id + 多語言 OCR 關鍵字 + region + 閾值），語言只是 locale 表。
4. **巨型檔案與 God-function**：task.mirror.py 1378 行、sub_workflow.mirror_shop.py 1388、step.mirror_shop_skill_replace.py 1341；`_pick` 一個函式約 200 行 if 鏈。建議拆成畫面規則表 + 處理器註冊。
5. **只能前景＋PrintWindow**：視窗被遮就壞；觸控注入依賴遊戲接受 Pointer。我們若同樣前景模擬，應先驗證 touch 在遊戲是否可行，備案 `SendInput` 滑鼠；截圖可評估 Windows Graphics Capture（仍需前景）。**沒有背景輸入可學**。
6. **Python 原始碼即 workflow，且由 AI 生成**（docs/faq.md：預設資源包是作者與 Agent 一起做的）：品質靠現場補丁堆疊，大量「按 Run 編號打補丁」註解與重複常數（同一組 region 在 task.mirror / event / battle / floor_gift 各抄一份，註解還寫「自 xxx 複製」）。我們應單一來源 + 測試。
7. **沒有外部通知、沒有排程、沒有「打輸即停」選項**；失敗預設 Accept results，plan 對 defeat 只是 break 剩餘次數。我們需自行實作：偵測 `battle/defeat` → 停止主迴圈 → Windows toast／Discord webhook；結算規則固定 claim。
8. **GUI 與框架過度膨脹**：Agent／MCP／開發者面板／分享匯入匯出佔了大半（developer_gui.py 2411 行、gui.py 1793、sharing_gui.py 1485）。非核心，我們不需要。
9. **魔術等待秒數遍地**（0.5/0.6/0.9/1.0/1.2/1.5s 固定 sleep）而非等條件；視窗效能與網速不同易失準。建議以「等待畫面特徵出現／消失 + 逾時」取代固定睡眠。
10. **飾品偏好只有三級列舉**，不是權重；商店買不買以「流派白名單 ∪ prefer − consume」判斷，沒有「同畫面多選一取最高分」的評分。我們的關鍵字權重要自己定義：例如 `keywords: {charge: 100, tremor: 80, bleed: 60}`，對可選項計 sum(命中關鍵字權重) 取最大，同分依設定順序。
11. **AGPL**：若直接移植會把我們的專案帶進 AGPL；只借設計沒問題（符合我們條件）。
12. **OCR 速度**：整屏 PP-OCRv6 約 1 秒/幀，每輪都 OCR 讓節奏慢且 CPU 重。我們可優先模板、OCR 只在模板失效或需讀文字（飾品名、體力、事件選項）時用，並用區域裁切 + 快取。

### 6.3 對照我們條件的建議

| 我們的條件 | LALC 做法 | 建議 |
|---|---|---|
| 視窗大小不固定 16:9 | 強制 1280x720 | 截圖後 resize 到基準尺寸比對，座標比例化 |
| 英文／繁中 | en/zh_CN 模板標籤 + 雙語 OCR 關鍵字 | 繁中與簡中字形不同，**不能沿用其 zh 模板與簡中關鍵字**；用 locale 表 + 自己的模板 |
| 戰鬥 P+Enter | 相同（含驗證 win_rate_selected 才按 Enter） | 照做，並加「P 後驗證選中」 |
| 飾品／主題包關鍵字權重 | prefer/default/consume 三級 + 流派白名單 | 自訂權重評分（見上） |
| 打輸停下通知 | 無（預設 Accept + 結算規則） | 偵測 Defeat 即停 + 通知 |
| 結算一律消耗資源 | `reward_rules` 可設 claim/give_up | 固定 claim |
| 前景模擬輸入 | SendInput + 觸控注入 + 接管偵測 | 參考注入標記與接管機制 |
| 漂亮 GUI | QFluentWidgets | 可用 Fluent 風格（PySide6-Fluent-Widgets 授權需自查） |

---

## 附錄

### A. 重要檔案索引
- 框架：`src/lalc/actions.py`（Trusted Actions 契約，docstring 即 API 文件）、`runtime.py`（執行器／恢復）、`focused.py`（視窗／截圖）、`control.py` + `windows_input.py`（輸入／接管）、`recognition.py` / `feature_matching.py` / `ocr.py`（辨識）、`manifest.py`（載入驗證）、`gui.py`。
- Skills（寫 workflow 的規範，可讀性高）：`src/lalc/skills/workflow-conventions/`（dispatch-and-wait.md、recovery-rules.md）、`limbuscompany-knowledge/SKILL.md`（術語與遊戲知識；含 20+ 張鏡牢各畫面截圖 mirror-*-page.png，可當我們收集畫面清單的參考）。
- 資源包：`packaging/default-resources.zip` → `sharing.json`（958 物件：1 workflow、943 assets、4 pages、9 skills）。
- 我解開的對照副本（暫存，非交付物）：`C:\Users\danny\AppData\Local\Temp\claude\C--Users-danny\a1e09326-efc1-4d1a-824a-671041b97c99\scratchpad\research\res\named\<邏輯名>.py`；原始 LALC clone 在同層 `research\lalc`。

### B. Manifest 組件清單（120）摘要
- task：check_game_ready、exp、leave_luxcavation、mirror、thread
- sub_workflow：battle_till_end、event、mirror_enter、mirror_exit、mirror_gift_select、mirror_halt、mirror_pathfind、mirror_reward_card、mirror_reward_settlement、mirror_sell_gift_maintain、mirror_shop、mirror_shop_fuse、mirror_theme_pack、stamina_convert、team_list_drag_top
- step（約 100 個）：battle_*、event_*、mirror_*（gift/path/shop/sell_gift/theme_pack/reward_card/star/team…）、select_team_*、stamina_charge_*、wait_*、probe_*（開發探針）
- recovery：downloading、game_window、popup_*（9 條）、title_to_main

### C. 未確認／限制
- 沒有執行任何程式，所有結論來自讀碼；閾值為程式內常數，實際效果未驗證。
- 休息／治療節點、Hard 模式實跑、`step.mirror_finished` 收尾細節、`_pick` 的完整分派順序（部分區段僅略讀）未深讀。
- 引用行號以解開的 `named/*.py` 與 `src/lalc/*.py` 為準；資源包內檔名為 sha256，需對照 manifest。
