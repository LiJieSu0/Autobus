# AALC（AhabAssistantLimbusCompany）研究報告

- 對象：KIYI671/AhabAssistantLimbusCompany v1.0.9，AGPL-3.0，Python >=3.12（`pyproject.toml:1-12`）
- 原始碼位置（唯讀 shallow clone）：`C:\Users\danny\AppData\Local\Temp\claude\C--Users-danny\a1e09326-efc1-4d1a-824a-671041b97c99\scratchpad\research\aalc`
- 下文路徑皆相對於該 repo 根目錄。只讀不執行；沒有跑任何程式。行號為約略值，以檔案為準。
- 授權提醒：AGPL-3.0，我們只參考設計，不複製程式碼與圖片資源（圖片素材另有來源聲明，見 README 末段）。

---

## 1. 完整功能清單

主流程入口：`tasks/base/script_task_scheme.py:356 script_task()`。固定順序：`init_game` -> 若在戰鬥中先打完 -> 日常 -> 領獎 -> 狂氣換體 -> 鏡牢 -> 收尾動作。

### 1.1 日常（`daily_task`）
- 經驗本（EXP luxcavation）與紐本（thread luxcavation）：`tasks/daily/luxcavation.py`；流程 `onetime_EXP_process` / `onetime_thread_process`（`script_task_scheme.py:55-84`）。
- 設定：`set_EXP_count`、`set_thread_count`、`daily_teams`（用哪支隊）、`use_continuous_combat` + `use_continuous_combat_select`（連續作戰，單場最多幾次，超過則分批 `_batch_combat`）、`targeted_teaming_EXP/thread` 依星期選隊（`EXP_day_1_2`…、`thread_day_1..7`；見 `assets/config/config.example.yaml`）。
- 連續作戰會點「連續戰鬥」框再點 + 號到指定次數，失敗降級嘗試下一關（`luxcavation.py:8-45,70-76`）。

### 1.2 領獎（`get_reward`）
- 三項可各自勾選：任務（日/週/賽季）、通行證、郵件（`claim_mission_rewards` / `claim_battle_pass_rewards` / `claim_mail_rewards`）。`script_task_scheme.py:110-121`，`tasks/daily/get_prize.py`。
- 通行證紅點用顏色遮罩 + 連通域偵測（`get_prize.py:11-17 pass_red_dot_mask`），而非模板；賽季頁用拖曳捲動 5 張卡高度（`get_prize.py:41-47`）。
- 鏡牢跑完後可「再領一次獎」（`re_claim_rewards`）。

### 1.3 狂氣換體與體力
- 狂氣換腦啡肽（`buy_enkephalin`）：次數 0-3（`set_lunacy_to_enkephalin`）；`Dr_Grandet_mode`（葛朗台模式：OCR 讀下一點體力回復倒數，>=5:20 才換）；`skip_enkephalin`（跳過合成）。`tasks/base/make_enkephalin_module.py:11-40,178-230`。
- 自動合成腦啡肽模組（「餅」）：`make_enkephalin_module`；當前體力以二值化 + OCR 讀 `xx/yy`（`make_enkephalin_module.py:44-70`）。
- 小工具「生產模組」（`tasks/tools/production_module.py`）：獨立執行緒迴圈等待體力、自動合成。

### 1.4 鏡牢（`mirror`）
總開關與次數：`set_mirror_count`、`infinite_dungeons`（9999 次）、`hard_mirror`（困難）、`auto_hard_mirror`（週四自動切困難，3 次機會，`script_task_scheme.py:87-92`）、`floor_3_exit`（只打三層）、`save_rewards`（困牢存獎勵不領）、`no_weekly_bonuses`（不使用每週加成）、`hard_mirror_single_bonuses`（困牢單次加成）、`select_event_pack` / `skip_event_pack`（第五層最左活動卡包選/跳）、`not_skip_whitegossypium`（不跳白棉花）、`fight_to_last_man`（打到全滅）、`mirror_keyboard_navigation` / `mirror_keyboard_simple_pathfinding`（鍵盤尋路）。

多隊輪替：`teams_be_select`、`teams_order`、`teams_active_queue`（單一事實來源），每跑完一次 `rotate_team_queue`（`script_task_scheme.py:289-353`）。隊伍可固定用途（只打普通/只打困難：`fixed_team_use(_select)`）。

每支隊伍的設定（`config.example.yaml` 的 `teams.<n>`，約 60 欄；schema 在 `module/config/config_typing.py`）：
- 體系 `team_system`（0-9：burn/bleed/tremor/rupture/poise/sinking/charge/slash/pierce/blunt，`tasks/__init__.py:1-12`）、罪人 12 人選取與順序（`chosen_sinners`、`sinner_order`）、編隊碼（`use_team_code`/`team_code`，`team_formation.py:283`）。
- 商店：`shop_strategy`（0 不合成 / 1 合成 / 2 激進合成）、`do_not_heal/buy/fuse/sell/enhance`、`only_aggressive_fuse`、`do_not_system_fuse`、`only_system_fuse`、`aggressive_also_enhance`、`aggressive_save_systems`、`after_level_IV`（合成 4 級後換策略）、`shopping_strategy(_select)`（自訂購物 0-5）、`max_keyword_refresh` / `max_normal_refresh`、`ignore_shop`（5 層各自可略過）、`use_starlight`（用星光換錢）、`system_<keyword>`（要捨棄的體系飾品）。
- 第二體系：`second_system`、`_select`、`_setting`（何時啟用）、`_action`（4 個行為開關）。
- 開局：`opening_bonus`（星光加成 10 項，0/1/2/3 = 未選/基礎/+/++）、`opening_items(_select/_system)`（開局飾品體系與排序，6 種排列 `tasks/__init__.py` `start_gift`）、`observe_ego_gift(_selected)`（觀測飾品）。
- 戰鬥：`avoid_skill_3` / `prioritize_skill_3`、`defense_first_round`、`defense_for_solo(_turns)`（小指良單通連續防禦）、`skill_replacement(_select/_mode)`（技能替換 5 模式）。
- 其他：`reward_cards(_select)`（獎勵卡優先序 4 種，`tasks/mirror/reward_card.py:8-33`）、`re_formation_each_floor`、`normal_to_hard_floor`、`use_custom_theme_pack_weight`（隊伍專屬主題包權重檔）、每隊歷史耗時統計（`total_mirror_time_*`、`mirror_*_count`）。

### 1.5 小工具（`tasks/tools/`）
- `infinite_battle.py`：無限戰鬥（獨立 QThread，全域熱鍵可停）。
- `production_module.py`：生產（合成腦啡肽）循環。
- `screenshot_module.py`：截圖工具（給開發者製作模板）。

### 1.6 系統／周邊功能
- 啟動／重啟遊戲、設定視窗尺寸（720/900/1080/1440/1800/2160 六檔）、位置（free/四角/center）、防誤觸（`set_reduce_miscontact`）。`module/game_and_screen/screen.py`。
- 定時執行：4 組排程（`autodaily*`，各含啟用日常/領獎/換體/鏡牢與結束動作）；開機自啟、最小化到系統匣。
- 結束後動作：`after_completion_actions`（關遊戲/關模擬器/關 AALC，可複選）+ `after_completion_power_action`（無/睡眠/休眠/鎖定/關機，單選）。`module/system_actions.py`。
- 通知：Windows Toast（`app/windows_toast.py`），執行結束送出總耗時；`resonate_with_Ahab` 播亞哈語錄 mp3。**沒有 Discord/Line 等外部通知**；`check_update` 會連 GitHub / Mirror酱 CDK。
- 快捷鍵：Ctrl+Q 終止、Alt+P 暫停、Alt+R 繼續（可改，`module/hotkey_listener.py`；暫停旗標在 `module/automation/input_handlers/__init__.py:13-35`，所有輸入前 `wait_pause`）。
- 模擬器模式：MuMu / BlueStacks 5 / 通用 ADB（`pyminitouch`、maatouch；`module/automation/input_handlers/simulator/`），可啟動模擬器、重連 ADB。我們不需要。
- 自動更新與「圖片資源同步」（`module/resource_sync/`、`module/update/`）、公告板、HDR 偵測警告（`module/game_and_screen/hdr.py`；`script_task_scheme.py` `_warn_if_game_monitor_hdr_enabled`）、防系統休眠（`experimental_keep_screen_awake`）、記憶體保護（>90% 清模板快取，`automation.py:834-842`）、讀 Limbus 註冊表檢查渲染比例（`script_task_scheme.py` `_get_game_rendering_scale`，HKCU\Software\ProjectMoon\LimbusCompany）。
- 單例實例：socket 127.0.0.1:62333 把命令列參數轉給既有實例（`main.py:76-105`）；強制管理員（`pyuac`，`main.py:34-41`）。

---

## 2. 架構

### 2.1 分層
```
main.py / app/*                GUI（PySide6 + qfluentwidgets）
  mediator.py                  Qt Signal 匯流（任務執行緒 -> UI，避免跨層直接操作）
tasks/base/script_task_scheme  任務排程（QThread: my_script_task）
tasks/{daily,mirror,battle,event,teams,base,tools}   業務流程（各自 while 迴圈）
module/automation/automation.py  Automation 單例：截圖、模板/OCR/特徵查找、點擊
  screenshot.py                截圖後端
  input_handlers/              輸入後端（Background/Input/WindowMove/模擬器）
  ocr/ocr.py                   RapidOCR 包裝
module/game_and_screen/        視窗句柄、視窗尺寸、啟動遊戲
module/config/                 pydantic 設定 + yaml
utils/image_utils.py, path_manager.py   模板載入/縮放/路徑淘汰
```
- 單例用 `SingletonMeta`（`utils/singletonmeta.py`）；全域 `auto`、`cfg`、`ocr`、`screen`、`log`。

### 2.2 任務／狀態機
- **沒有顯式狀態機**。每個流程是一個 `while True:` 迴圈：截圖 -> 依優先序 `if auto.find_element(畫面特徵): 處理; continue` 的長 if 鏈，最後落到「防卡死」分支遞減計數。最典型是 `tasks/mirror/mirror.py:226 Mirror.run`（約 500 行 if 鏈，涵蓋結算、主題包、尋路、選隊、戰鬥、飾品、事件、商店、獎勵卡、開局、回主畫面）。
- 「畫面即狀態」的好處：可從任何畫面接續（中途啟動、斷線重連）；壞處：可讀性差、順序敏感、單檔過大（`mirror.py` 1636 行、`in_shop.py` 1518 行）。
- 子流程（商店、事件、飾品、主題包）也各自 `while` + 退出條件（回到 `legend_assets.png` = 鏡牢路線圖）。
- 外層：`Mirror_task` 迴圈選隊 -> `onetime_mir_process` -> `Mirror(team_setting, team_num).run()`（`script_task_scheme.py:86-108,289-353`）；`Mirror.__init__` 先 `model_copy(deep=True)` 避免改到原設定（`mirror.py:49-50`）。

### 2.3 截圖
- `module/automation/screenshot.py`：
  - 背景模式（預設 `background_click: True`）：`win32gui.GetWindowDC` + `win32ui` 建相容 DC/Bitmap + `windll.user32.PrintWindow(hwnd, dc, 3)`（flag 3 = PW_RENDERFULLCONTENT，`screenshot.py:179-235`），可截被遮蓋的視窗。
  - 前景：GDI `BitBlt`（`take_screenshot_gdi`，`:67-139`），失敗退 `pyautogui`（`:141-175`）。
  - 模擬器：MuMu API / adb screencap。
  - 回傳 PIL，預設轉灰階（`gray=True`）；需要顏色時 `take_screenshot(gray=False)`。
- `automation.py:345-392`：截圖有**最小間隔**（`screenshot_interval` 預設 0.85s）、連續失敗 60s 就 `taskkill` 遊戲並 `init_game()` 重開。
- 監控執行緒共用「最近一幀」快取（`take_monitor_screenshot(max_age)`，`automation.py:176-190`），避免與業務執行緒搶截圖。

### 2.4 輸入
- `module/automation/input_handlers/input.py` 三種：
  - `BackgroundInput`（預設）：設定游標位置 + 發滑鼠 down/up，鍵盤用 `SendMessage/PostMessage` 送 `WM_KEYDOWN/UP`（`key_down` `:573-585`，`use_post_message` 切換）；有 `set_active`、`move_back` 還原滑鼠位置。
  - `Input`（前景）：pyautogui/win32 實體輸入（`:141`）。
  - `WindowMoveInput`：把視窗移到螢幕外座標（-32000）再操作的「視窗移動後台」（`:686-960`）。
- `Automation.init_input` 依 `win_input_type` 綁定，並用 `_run_business_interaction` 包裝所有 `mouse_/key_/input_` 方法，支援「暫停業務輸入但讓監控執行緒可輸入」（`automation.py:62-120,138-158`）。
- 點擊加入 +-10 px 隨機偏移（`calculate_click_position`，`automation.py:256-270`）；點擊間隔 `mouse_action_interval` 預設 0.5s、按下 0.1s。
- 戰鬥鍵：`key_press("p")` -> `sleep(0.5)` -> `key_press("enter")`（`tasks/battle/battle.py:178-180`）。

### 2.5 影像辨識
- 模板比對：`cv2.matchTemplate(..., TM_CCOEFF_NORMED)`，**灰階**（`utils/image_utils.py:230-265`）。預設門檻 `threshold=0.8`（`find_element` 簽名，`automation.py:411-421`）；常見覆寫 0.75/0.85/0.9/0.7。
- 搜尋範圍三檔 `auto.model`：`clam`（只搜模板原位 +-30 px）、`normal`（+-100 px）、`aggressive`（全畫面）（`image_utils.py:237-265`）。「黑幕模板」（檔名 `*_assets.png`，整張 2560x1440 黑底只留元件）自動求 bbox 並裁切（`automation.py:747-764`）。失敗次數增加時漸進升級 clam -> normal -> aggressive（`tasks/base/__init__.py update_model_for_retry`；`mirror.py:518-531`）。
- 多目標：`matchTemplate` + `np.where(res>=thr)` + 距離 NMS（`image_utils.py:270-293`）。
- ORB 特徵比對（`find_feature_element`，`automation.py:680`、`image_utils.py:358`）用在路線圖節點圖示（商店/事件/戰鬥/精英，`search_road.py:111-132`）。
- 顏色遮罩 + 連通域：`ImageUtils.match_color_regions`（`image_utils.py:296-340`），用於樓層「CLEAR」紅章計數（`tasks/mirror/get_floor.py:9-37`）、通行證紅點。
- **ONNX 物件偵測（YOLO 風格）**：`assets/model/best.onnx`，輸入 960x544 letterbox、conf 0.4、NMS 0.4/0.5，7 類：battle / boss_battle / event / focused_encounter / risky_encounter / shop / abnormality_focused_encounter（`search_road.py:410-491`）。onnxruntime 1.20.1。
- OCR：RapidOCR（PP-OCRv4 mobile，det/rec 皆 CH，ONNXRuntime；`module/ocr/ocr.py:11-26`）；先轉灰階再 **CLAHE**（clip 2.0, 8x8）（`:48-51`）。OCR 結果轉 dict 後做「子字串、忽略空白」匹配（`automation.py:542-600`，`find_str_in_text`）。
- 事件成功率：先把紅色（低/極低）像素塗黑再灰階比對「極高/高/一般」模板，找不到才比「低/極低」，最後 OCR + 編輯距離 1 的模糊匹配兜底（`tasks/event/event_handling.py:41-130`、`black_out_red :134-145`、`extract_levels :190+`）。

### 2.6 多解析度
- 模板全以 **2560x1440** 擷取；載入時依 `cfg.set_win_size / 1440` 縮放（<1440 用 `INTER_AREA`，>1440 用 `INTER_LINEAR`），再轉灰階（`image_utils.py:120-148`）。
- 程式內硬編座標一律寫成 1440 基準再乘 `scale = cfg.set_win_size / 1440`（例：`mirror.py:1377` acquire_ego_gift、`search_road.py:61-81`）；少數流程用 1080 基準（`select_theme_pack.py:57`、`mirror.py:877`）——兩套基準並存是技術債。
- **關鍵限制：AALC 不支援任意視窗大小**。它自己用 `SetWindowPos` 把遊戲視窗調成 6 個固定檔（`screen.py:334-363,407-440`），並反覆檢查 `width != set_win_size*16/9` 就重設（`screen.py:345-358`）。使用者手動拉大小會被改回。我們的「視窗大小不固定」需求需另做（見 6.2）。
- 模擬器模式則用 `set_win_size` 當成虛擬解析度。

### 2.7 多語言
- 圖片目錄 `assets/images/{default,dark}/{zh_cn,en,share}/…`（`utils/path_manager.py:8-14`）；`share` 為語言無關資源。zh_cn 與 en 各自有獨立模板（`assets/images/default/en|zh_cn|share/{base,battle,enkephalin,event,home,mail,mirror,pass,teams}`）。
- **自動偵測語言/主題**：不讀使用者設定，而是對同一目標同時匹配所有存在的路徑，比較命中結果，差距 >0.15（`MATCH_GAP`）才下結論，然後淘汰不用的路徑並清快取（`automation.py:773-824`、`path_manager.py`、`assets/doc/zh/image_recognition.md`）。
- 文字 OCR 比對用 `find_language_text(zh, en)`：語言已知只比對該語言，未知時先中後英，命中後鎖定語言（`automation.py:602-650`）。
- 主題包名稱 key 是「片段」（如 `forgot`、`nagel`、`nag`、`dev`），中英各一份清單（`theme_pack_list`/`_cn`/`_hard`/`_hard_cn`）。
- 不支援繁體中文（只有 zh_cn 與 en，並要求零協簡中語言包，README「注意事項」）。我們要支援繁中：需自建 zh_tw 模板與 OCR 詞表（PP-OCR CH 模型可讀繁體，但需實測）。

### 2.8 資源組織
- 命名慣例：含黑幕完整截圖 `*_assets.png`；只要 bbox 用 `*_bbox.png`；純元件圖不加後綴（`assets/doc/zh/image_recognition.md`）。
- 鏡牢資源依用途分目錄：`mirror/{road_in_mir,road_to_mir,shop,theme_pack,claim_reward,get_reward_card}`；商店有 `must_purchase/`、`must_be_abandoned/`、`fusion_result/`、`keyword/`、`enhance_gifts/` 等子目錄，程式用 `os.listdir` 動態收集（`tasks/mirror/__init__.py:1-11`）。
- 設定：`assets/config/config.example.yaml`、`theme_pack_list.example.yaml`；使用者設定存 `config.yaml`，有 `config_version` 時間戳遷移（`module/config/config.py:55-190`）與備份。
- 工具：`scripts/image_similarity.py`、`scripts/build_image_resource_manifest.py`、`tests/test_theme_pack_catalog.py`（用 AST 檢查主題包權重表與 UI 對應）。

---

## 3. 鏡牢流程細節

### 3.0 總覽（`Mirror.run`，`tasks/mirror/mirror.py:226-790`）
單一大迴圈，優先序大致為：
1. 結算畫面（`claim_reward/battle_statistics`、`claim_rewards`+`complete_mirror_100%`、`use_enkephalin`）-> break 進結算迴圈（`:259-277`）
2. 「到視窗」設定頁 -> 點離開（`:280-284`）
3. 主題包頁（`feature_theme_pack_assets.png`）-> `get_floor` -> `select_theme_pack`（`:287-310`）
4. 事件加成選擇（`event_effect_button`）
5. 路線圖（`legend_assets.png`）-> `search_road`（`:333-370`）
6. 選隊頁（`select_team_stars_assets`）-> `select_mirror_team`
7. 戰鬥配隊頁（`teams/identify_assets`）-> `team_formation`／`check_team`
8. 戰鬥中（`battle/more_information`、`in_mirror`、回合 OCR "turn"、`win_rate_card`+`gear_right`）-> `battle.fight`（`:408-432`）
9. 夢星（`dreaming_star/coins`）-> `enter_mir_with_star`
10. EGO 飾品選擇（`acquire_ego_gift_card` 等）-> `acquire_ego_gift`
11. 事件（`event/skip`）-> `event_handling`；商店（`shop_coins`）-> `in_shop`；獎勵卡 -> `get_reward_card`
12. 主畫面 `home/drive` -> `road_to_mir`；鏡牢入口；開局飾品；觀測飾品
13. 以上皆不中 -> 「防卡死」：點空白、`retry()`、遞減 `main_loop_count`（250）並升級辨識模式；<0 就 `back_init_menu()`，超過 5 次丟 `backMainWinError`（`:~447-470`）。

### 3.1 進場（`road_to_mir`，`mirror.py:142-224`）
- 從主畫面點 `home/drive`、`mirror_dungeons`、`enter`；有「繼續」(`resume_assets`) 直接接；檢查「十層無限鏡牢」按鈕，OCR 看有沒有 "off" 決定是否關閉（`:174-186`）。
- 防呆：商店/路線圖/事件/獎勵卡/選隊/夢星/主題包任一出現就跳出，交回主迴圈。
- `bequest_from_the_previous_game`：上一局遺留的結算畫面也能領。

### 3.2 選隊（`select_mirror_team`，`mirror.py:1092`；`tasks/teams/team_formation.py`）
- 兩種模式：用 OCR 讀隊名（需保持「TEAM #n」）或依序號（`select_team_by_order`）。
- 日常用 `select_battle_team`：以 `teams/identify_assets` 為錨點 +「相對偏移 x scale」點選，列表翻頁用拖曳距離計算（`team_formation.py:80-135`）。
- 編隊碼：點「隊伍代碼」->「載入」-> `input_text` 以 WM_CHAR 逐字送入 -> 確認，最多重試 3（`team_formation.py:283-339`）。
- 戰前配隊：`team_formation(sinner_order)` 先清空再依序點 12 罪人頭像（每格 270 px、第二排 +500 px，皆 x scale）（`team_formation.py:52-77`）；人數超過上限時用 OCR 讀 `n/m` 與每位選中者的序號，取消多餘者（`deal_with_spills :198-270`）。
- 戰鬥間檢查剩餘戰力：OCR 找 `5/5..9/9` 這類字樣（`check_team :273-280`）；少於 5 人能戰就 `re_start`（放棄重開）。

### 3.3 開局：星光與飾品
- 夢星（`enter_mir_with_star`，`mirror.py:793-872`）：開局星光加成 `opening_bonus` 10 項；`use_starlight` 可換錢（GUI 為 `starlight_bonus.py`）。
- 開局 EGO 飾品（`select_init_ego_gift`，`mirror.py:886-963`）：
  - 依體系圖示選分頁，斬/突/打需先向上拖曳捲動（`:915-924`）。
  - 每體系 3 個選項圖 `select_init_gift/{system}_ego_gift_{1,2,3}.png`；順序由 `start_gift` 6 種排列表決定；**辨識降級**：0.8 -> 0.7 -> 以確認鈕為錨點偏移座標（`_click_init_gift_row` `:873-884`，row_dy 為 -490/-330/-170 乘 s）。
  - 每輪迴圈最頂端遞減 `loop_count`，保證有限步數內結束（`:905-907` 註解）。
- 觀測飾品（`select_observe_ego_gift`，`mirror.py:965`；GUI `observe_ego_gift_selection.py`）。
- **注意：AALC 的開局/道中飾品選擇是「體系圖示」+ 固定順序，不是關鍵字權重**；只有主題包與商店有關鍵字邏輯。

### 3.4 選主題包（`tasks/mirror/select_theme_pack.py`）
- 偵測卡包：`theme_pack_features.png` 多目標；以每張卡位置推算裁切框（-210/-60 ~ +60/+390，乘 `scale = win/1080`）做 OCR。
- 權重表：`theme_list.get_effective_theme_pack_list(hard, lang, team_num, use_custom)`（`module/config/config.py:751`）。OCR 文字做子字串匹配，**dict 插入順序決定先中先贏**（`tests/test_theme_pack_catalog.py` 檔頭註解）；未命中用 `未知/unknown` 預設權重（預設 -5）。
- 決策：取最大權重；若 `max_weight >= preferred_thresholds` 直接選，否則點「刷新」最多 3 次，仍不達標就選當前最高（`select_theme_pack.py:100-160`）。
- 第 5 層活動包特例：`select_event_pack`（選最左）/ `skip_event_pack`（排除最左）。
- 選擇動作是 `mouse_drag_down`（拖曳卡包），不是單純點擊。
- 難度切換：`switch_theme_pack_difficulty` 以 `normal_assets`/`hard_assets` 判斷目前難度再點切換（`:14-32`）。

#### 設定檔格式（主題包）
- `assets/config/theme_pack_list.example.yaml`：頂層四個 mapping：`theme_pack_list`（英文普通）、`theme_pack_list_hard`、`theme_pack_list_cn`、`theme_pack_list_hard_cn`；內容為 `關鍵字片段: 整數權重`（正數偏好、0 中性、負數避開，例如 `chick: 1`、`outcast: -1`、`flowers: -5`），註解說明包內敵人與道中傷害建議。`config.example.yaml` 尾段也有 `theme_pack_list` 區塊。
- 每隊可獨立權重檔 `theme_pack_weight_team_<n>.yaml`（`config.py:660-775`）；載入時與預設 deep merge，缺的 key 補回並回寫。
- `preferred_thresholds` 控制是否為了更好的包去刷新。

### 3.5 選路節點（`tasks/mirror/search_road.py`）
決策鏈（`mirror.py:1138-1211 search_road`）：
1. （可選）鍵盤簡單尋路：永遠按上（`search_road_simple_keyboard`）。
2. **ONNX 路線圖**（`MirrorMap.get_next_step` -> `search_road_from_road_map`）：
   - 先把巴士（`mybus_default_distance.png` 模板）拖到固定位置（x<150*scale, y 約 690*scale），最多 5 次（`search_road.py:293-318`）。
   - YOLO 偵測所有節點（7 類，過濾巴士右側）-> 以 x 分欄、y 分列 -> 以模板確認相鄰欄的道路連線（`identify_road`）-> 建 `RouteGraph`，**Dijkstra 找最小權重路徑**到 boss（`find_min_weight_route :742`），輸出 U/M/D 序列並快取，每層只算一次。資料格式見 `assets/doc/zh/镜牢寻路数据格式.md`。
   - 節點權重（舊版啟發式 `get_node_weight :111-132`）：`shop`、`event` = 3，`battle` = 2，`risky_encounter` = 1，`focused_encounter` = 0，未知 = -5；即「優先事件/商店節點」。
   - 走法：點巴士 + 偏移 `[500, 50/450/-400] x scale`，再點「進入」（`enter_next_node :57-78`）；或鍵盤上/下/右。
3. 失敗回退：最近節點法（`search_road_default_distance`）-> 最遠節點法（僅前景輸入）-> 退出鏡牢重進。

### 3.6 戰鬥（`tasks/battle/battle.py`）
- 基本：`P`（自動排最高勝率）-> 0.5s -> `Enter`（`:178-180`）。偵測是否真的進入戰鬥（`pause_assets`），沒進就設 `mouse_click_rate=True`，下回合改點勝率卡（`:182-196`）。
- 判斷戰鬥畫面：`turn_assets`、`win_rate_card`+`gear_right`、`in_mirror`、OCR "turn"；播片中 `sleep(2*waiting)`（`:240-250`）。
- 變體：第一回合全員防禦、小指良單通連續防禦、避免/優先 3 技能（連結戰 `_chain_battle` 以拖曳連線，`:605-683`）、全員防禦；異想體戰另有 `schadenfreude` 判斷（`:114-125`）。
- **戰敗處理**：全員死亡畫面（`battle/dead_all`）-> 點確認；`fail_times` 累計 5 次 -> `fight()` 回傳 False -> 主迴圈 `re_start()`（放棄、點「forfeit」，重置樓層與計時，重新開始整局，`mirror.py:365-369,1213-1240`）。**不會停下通知，而是自動重開**。
- 戰中陣亡過多：非 `fight_to_last_man` 時，偵測 `battle/dead` + OCR「阵亡/dead」後放棄（`battle.py:~290-300`）。
- 逾時：每場 `check_times(start_time, timeout=900+300*combat_count)`（`battle.py:~248`）。

### 3.7 事件（`Mirror.event_handling`，`mirror.py:1241-1375`；`tasks/event/event_handling.py`）
- 先連點 skip（`event/skip_assets` x6）。依 `event_chance` 計數器切換階段：點第一選項 / 多目標全點 / OCR 找「判定|check」/ 結束鈕 OCR 找 `continue|proceed|commence|choices|confirm|行判|始战|继续`（`:1262-1300`）。
- 判定事件：選擇成功率最高的罪人，順序 very high > high > normal > low > very low（`SUCCESS_LEVEL_PRIORITY`），模板門檻 0.74；全失敗則以 OCR，再不行輪替點底部 12 罪人頭像兜底（座標 `(150+140i)*scale, 1300*scale`，`event_handling.py:80-105`）。
- 小指良單通模式避開「？？？」選項（`click_option_avoiding_unknown :107-130`）。
- 事件選項沒有權重設定；決策是固定規則。

### 3.8 商店（`tasks/mirror/in_shop.py`，`Shop.in_shop :1330-1440`）
- 順序固定：技能替換 -> 治療 -> 出售 -> 購買 -> 合成 -> 升級；每步各有 `do_not_*` 開關，用旗標 + `continue` 確保每步只做一次（`:1356-1405`）。出口迴圈用 `leave_assets`/`leave_shop_confirm` 離開，同樣有漸進升級計數（`:1410-1440`）。
- 購買（`buy_gifts :100-345`）：
  1. 必買（`must_purchase/` 資料夾每張模板，如 carmilla、homeward、lithograph、phlebotomy_pack、piece_of_relationship），門檻 0.85；
  2. 激進合成模式買 IV/III 級素材（`level_IV_to_buy`/`level_III_to_buy`，0.82）；
  3. 本體系飾品（`enhance_gifts/shop_<system>.png` 多目標，0.85），依 y 列分組後排序，**購買後版面位移要重算座標**（`re_sort_points :109-145`）；流血體系會用 OCR 排除「白棉花」；
  4. 第二體系同理；刷新有關鍵字刷新 / 普通刷新次數上限（`max_keyword_refresh`/`max_normal_refresh`）。
- 金額判定：OCR `my_money_bbox` 讀金幣，失敗會放大 2 倍重試（`_get_cost :1441-1500`）。
- 無用飾品出售：`must_be_abandoned/` 模板 + `system_<keyword>` 勾選的捨棄體系。
- 合成：`fuse_useless_gifts`（一般）/ `fuse_useless_gifts_aggressive`（激進）/ `fuse_system_gifts`（體系）；合成結果若為 IV 級會切換後續策略（`after_fuse_IV :1164`）；可用星光補合成費（`fuse_use_starlight`）。
- 升級：`enhance_gifts`，用 `check_enhanced` 避免重複升級，記錄 `enhance_gifts_list`（`:1009-1160`）。
- 治療：`heal_sinner`（`:962`）。

### 3.9 休息／合成
- 休息（治療）屬商店內 `heal_sinner`；路線圖節點類別也沒有獨立 rest。**合成**在商店內完成（見 3.8）；合成結果模板在 `mirror/shop/fusion_result/`。

### 3.10 EGO 飾品獲得（`acquire_ego_gift`，`mirror.py:1376-1555`）
- 偵測 `acquire_ego_gift_card` 多目標，分 1 張 / 2 張 / 多張情況：
  - 先以 OCR 排除「白棉花/white gossypium」（需 >=2 命中才算），再 OCR 判斷「已持有 / Owned」，已持有者降權排序。
  - 多張時以 `acquire_ego_gift/<system>.png`（0.85，限定裁切）判斷是否為本體系，本體系優先；啟用第二體系時依設定也提升。
  - OCR 讀 `0/2、2/2`、`0/1、1/1` 決定要選 2 個、1 個還是全點，再按「選擇」。
- 飾品是「體系 + 持有狀態 + 白棉花黑名單」的簡單規則，沒有 per-gift 關鍵字權重檔。

### 3.11 獎勵卡（`tasks/mirror/reward_card.py`）
- 4 種預設優先序（星光 / 費用 / EGO 等排列，`:8-33`）；用狀態字串 `select_reward -> claim_reward -> wait_result` 的小狀態機，並有 `_CLAIM_RETRY_DELAY=5s` 重試。

### 3.12 結算（`mirror.py:526-710`）
- 先看是否 100% 完成（`complete_mirror_100%`、`clear`），否則 `failed=True`，走「放棄結算」（`claim_forfeit`）。
- 成功則：點 `claim_rewards` -> （可選）點掉每週加成圖示（`no_weekly_bonuses`；`hard_mirror_single_bonuses` 以 x 排序保留最左一個）-> **OCR 讀通行證經驗數字 `xN`**（5 次重試 + 備援裁切）-> 點 `use_enkephalin`（消耗腦啡肽領獎，預設流程）。`save_rewards` + 困牢則只領不消耗並結束。
- 結算迴圈最多 20 次辨識，`<0` 丟 `cannotOperateGameError`。完成後統計本隊平均耗時（需 5 層全從卡包頁計時才更新，`:~705-740`）。
- 樓層辨識 `get_floor`：開設定面板數 CLEAR 紅章 +1（`get_floor.py:35-70`）；樓層異常只記 log 不中斷。

---

## 4. 錯誤處理與穩定性

| 機制 | 做法 | 出處 |
|---|---|---|
| 漸進辨識模式 | 每個迴圈用 `loop_count` 倒數，clam -> normal -> aggressive，到 0 回主畫面 | `tasks/base/__init__.py:1-7`、`mirror.py:518-531`、`select_theme_pack.py:140-152` |
| 全域卡死偵測 | `check_times(start, timeout)` 預設 90s（`task_stall_timeout`，下限 30s）：`taskkill` 遊戲 + `init_game` + `back_init_menu` | `tasks/base/retry.py:107-125,70-78` |
| 回主畫面 | `back_init_menu()`：迴圈 30 次升級識別，逾時重啟；偵測維護提示（週四首爾 10-12 點）自動睡到維護結束 | `tasks/base/back_init_menu.py:11-60` |
| 斷線/伺服器錯誤 | `retry()`：偵測 connecting、retry_countdown、retry、try_again、clear_all_caches、only_option 等彈窗並處理；遊戲進程消失就重開 | `tasks/base/retry.py:128-173` |
| 獨立重試監控執行緒 | `RetryMonitor` 每 0.5s 用最近幀找「retry」鈕（門檻 0.9），找到就暫停業務輸入（`suspend_interactions`）、點擊、消失 2 幀後恢復；click_cooldown 2s | `tasks/base/retry_monitor.py:14-130` |
| 截圖失敗 | 連續 60s 取不到圖就殺遊戲重啟 | `automation.py:376-392` |
| 戰鬥逾時 | `900 + 300*combat_count` 秒 | `battle.py:~248` |
| 戰敗 | `dead_all` 處理 + `fail_times>=5` -> `re_start` 放棄重開 | `battle.py:~298-310`、`mirror.py:365-369,1213-1240` |
| 尋路失敗 | 多層退路（ONNX -> 最近 -> 最遠 -> 重進鏡牢） | `mirror.py:1138-1211` |
| 商店例外 | 自訂 `RestartGame` 例外跳出商店 | `in_shop.py:70-71,1437-1440` |
| 例外分類 | 自訂例外：`backMainWinError`、`cannotOperateGameError`、`netWorkUnstableError`、`withOutGameWinError`、`userStopError`、`InputAttributeError` 等；`my_script_task.run` 捕捉並傳給 UI | `module/my_error/my_error.py`、`script_task_scheme.py:448-478` |
| 暫停/終止 | `is_pause` 旗標 + `wait_pause()` 於每次輸入；Ctrl+Q 呼叫 `QThread.terminate()`（會留鎖，所以 `reset_safety_locks()` 換新鎖） | `input_handlers/__init__.py:13-35`、`script_task_scheme.py:480-486`、`automation.py:129-136` |
| 防呆 | HDR 警告、渲染比例警告、720p 警告；中途啟動接續（畫面即狀態） | `script_task_scheme.py` `_warn_if_game_monitor_hdr_enabled`、`script_task()` 開頭 |
| 啟動接續 | 啟動時若已在戰鬥中，先打完（`battle.fight`）並回傳是否為日常最後一場 | `script_task_scheme.py:~385-390` |

弱點：沒有「同一畫面連續 N 次同一動作無進展」的明確偵測，只靠計數遞減與整體逾時；沒有失敗截圖落盤（只有 log）。

---

## 5. GUI

- 框架：**PySide6 + PySide6-Fluent-Widgets（qfluentwidgets）**，`FramelessWindow` 自繪標題列（`app/my_app.py:26-35,91`）。i18n 走 Qt Linguist（`i18n/myapp_en.ts`，`QT_TRANSLATE_NOOP`）。
- 導覽頁面（`my_app.py:179-187`）：一鍵長草（`farming_interface.py`，左/中/右三欄：任務勾選、隊伍列表、執行/日誌）、幫助（內建 markdown 渲染 `markdown_it_imgdiv.py`）、小工具（`tools_interface.py`：生產模組、無限戰鬥、截圖）、設定（`setting_interface.py`：遊戲/模擬器/啟動遊戲/定時執行/個人化/更新/日誌/關於/主題包/實驗性 各 `BaseSettingCardGroup`）。
- 動態頁：隊伍設定 `team_setting_card.py`（1663 行，每隊獨立頁）、主題包權重 `theme_pack_setting_interface.py`（1256 行，有封面圖 `assets/app/theme_packs`）、開局星光 `starlight_bonus.py`、觀測飾品 `observe_ego_gift_selection.py`、公告板、更新對話、自訂 Pivot/分段控制 `widget/`。
- 結束後動作編輯器為 Flyout（`farming_interface.py:61-164`）。
- 執行緒模型：任務在 `QThread`，以 `Mediator`（Signal 單例，`app/mediator.py`）回報進度（`mirror_signal` 當前次數/總次數、`hdr_warning(Event)`、`request_focus` 等）。HDR 警告用 `Event.wait()` 讓任務執行緒阻塞到使用者確認。
- 熱鍵由 `pynput` 全域監聽（`module/hotkey_listener.py`）。
- 開發熱重載 `main_dev.py`（watchdog）。

---

## 6. 值得參考 / 不建議學

### 6.1 值得參考的設計
1. **畫面即狀態 + 優先序規則表**：任何時刻重啟都能從當前畫面接續，天然支援斷線/中途啟動（`mirror.py:226-790`）。我們可改成「宣告式」：`[(畫面特徵, handler, 優先序)]` 表，同樣的接續能力但可讀、可測。
2. **辨識範圍漸進放寬 clam/normal/aggressive**：預設只在模板原位附近匹配（快、低誤判），連續失敗才放寬（`image_utils.py:237-265`、`tasks/base/__init__.py`）。
3. **語言/主題自動偵測靠「多路徑同時匹配 + 分差」**，不依賴使用者設定（`automation.py:773-824`）。可借來做英文/繁中自動判斷。
4. **獨立 RetryMonitor 執行緒 + 業務輸入門**（`retry_monitor.py`）：伺服器錯誤彈窗不污染業務邏輯；業務暫停、監控可穿插點擊。
5. **ONNX 節點偵測 + Dijkstra 路徑 + 每層快取**（`search_road.py`）：比模板更抗 UI 變動；路徑只算一次（`MirrorMap.floor_map`）。節點類別與 conf 0.4 可作為我們自建資料集的起點（模型檔屬 AGPL 專案資產，不可直接使用；需自行標註訓練）。
6. **戰鬥只靠 P + Enter**，再以 `pause_assets` 驗證是否真的開打，失敗再改點勝率卡（`battle.py:178-196`）——與我們需求一致，且有「驗證 + 備援」。
7. **顏色遮罩 + 連通域取代模板**判斷徽章/紅點/樓層 CLEAR（`match_color_regions`、`get_floor.py`、`get_prize.py`）：對縮放、語言不敏感。事件成功率「先塗黑紅色再模板比對」（`event_handling.py:134-145`）同理。
8. **錨點 + 相對偏移**：用穩定元件（確認鈕、`identify_assets`）當錨點再偏移，而非全螢幕絕對座標（`mirror.py:873-884`）。
9. **辨識降級鏈**：模板 0.8 -> 0.7 -> 錨點座標 -> OCR（初始飾品、事件成功率）。
10. **每步驟有限步數保證**：計數放在迴圈最頂，任何 `continue` 都跳不過（`mirror.py:905-907` 註解）。
11. **設定 deep-merge 補齊 + 版本時間戳遷移 + 備份**（`config.py:55-190,802-822`）；主題包權重「全域 + 每隊覆蓋」。
12. **pydantic 做設定 schema**（`module/config/config_typing.py`），並有 `tests/test_config_schema.py` 把 example yaml 與 schema 對齊。
13. **Mediator Signal 單例**：任務執行緒不直接碰 UI（`app/mediator.py`）。
14. **統計耗時入設定**（每隊平均用時），可用來估時（`mirror.py:~705-790`）。
15. 主題包權重表附「道中傷害類型建議」註解（`theme_pack_list.example.yaml`），對使用者友善；測試保證 UI 與清單同步（`tests/test_theme_pack_catalog.py`）。

### 6.2 不建議學／我們需避開的地方
1. **強制調整遊戲視窗為 6 檔固定大小**（`screen.py:334-440`）：與「大小不固定的 16:9」衝突。建議：每次取客戶區實際尺寸，把截圖 `resize` 到單一基準（1440 或 1080），模板只維護一個尺度；座標用比例或基準座標再換算。AALC 反過來「縮放模板」，切換尺寸要清快取。
2. **兩套座標基準並存（1080 與 1440）**（`select_theme_pack.py:57` vs `mirror.py:1377`）與大量魔術數字（`500*scale`、`-210/-60/+390`）。我們用單一基準與命名常數／相對 ROI。
3. **巨型 if 鏈單檔 1600 行**（`mirror.py`、`in_shop.py`、`team_setting_card.py`）；邏輯、配置、座標混在一起，難測。
4. **單例全域 `auto`、`cfg` 隨處 import**，且 `auto.model` 是全域可變旗標，子函式修改後要靠呼叫者「還原」（`mirror.py:233-234` 註解「防止函数内修改后未还原」）。我們用 context 物件傳遞。
5. **`while auto.take_screenshot() is None: continue` 空轉**散落各處（無退避）。
6. **強制管理員 + 三套輸入實作**（`input.py`）；視窗會被改回大小、移出螢幕。PrintWindow 對 Unity/DX 視窗可能黑畫面，需實測。我們的需求是前景模擬輸入，保持單一路徑。
7. **`QThread.terminate()` 強殺並靠換鎖補救**（`script_task_scheme.py:480-486`）：建議改協作式取消旗標。
8. **戰敗 = 自動放棄重開**，與我們「打輸停下通知」相反；需自行實作停止點，且 `fight()` 回 False 的語意混了逾時與戰敗，要拆清楚。
9. **無外部通知**（只有 Windows Toast）；要自己做 Discord/Line 等。
10. **飾品選擇沒有關鍵字權重**：只有「體系圖示 + 已持有降權 + 白棉花黑名單」；我們要的「充電 > 震顫 > 流血」權重檔需自行設計。
11. **主題包關鍵字匹配是「依 dict 順序先中先贏」**（`tests/test_theme_pack_catalog.py` 檔頭註解），片段互為子字串易誤判；中英各一份清單維護成本高。建議改「最長匹配優先」或「分數相加」，並以測試驗證。
12. **不支援繁體中文**；OCR 只載 CH 模型，名詞表為簡中（`theme_pack_list_cn`）。
13. **模板圖片超大量且與 UI 版本綁定**，需要「圖片資源同步」子系統；我們可採「少量錨點模板 + 顏色/形態 + OCR」降低維護。
14. 點擊隨機偏移只有 +-10px，時間抖動僅靠固定間隔，無人性化。
15. 日誌詳細，但**沒有「失敗時存截圖」**；我們應在卡死/未知畫面時自動存圖與 OCR 結果。

### 6.3 對我們專案的直接建議（摘要）
- 截圖：`PrintWindow(..., 3)` 或 `mss`/DXGI；先實測 Limbus 視窗化能否截到；取客戶區後 resize 到基準。
- 辨識：基準尺寸模板 + `TM_CCOEFF_NORMED` 預設 0.8、ROI 優先、失敗放寬；英/繁中用「share 圖形錨點 + OCR 文字」減少雙語模板。
- 節點：先用模板/顏色做 MVP，再視需要標註資料集訓練小型 YOLO（ONNX）；路徑演算法可用 Dijkstra + 節點權重（事件/商店優先）。
- 戰鬥：P + Enter + `pause` 驗證；戰敗 -> 存圖 + 通知 + 停止。
- 結算：固定走「消耗資源」分支（對應 AALC `use_enkephalin` 流程 `mirror.py:600-660`）。
- 設定：YAML + pydantic；飾品/主題包關鍵字權重採「分數表 + 明確匹配規則」，並加 schema 測試。
- 架構：宣告式「畫面 -> handler」規則表、每個 handler 帶迴圈上限與逾時、全域 watchdog；GUI 與任務以訊號解耦。
