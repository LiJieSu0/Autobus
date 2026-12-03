依附件靜態審查，共列出 15 項。未執行指令；缺少場景辨識規則、`hotkeys.py`、`cancellation.py` 等實作，因此不能完整確認戰敗辨識與 F10 的端到端保障，相關風險標示「待確認」。以下路徑均相對於 `src/limbus_auto/`。

1. **高｜決策來源幀可能已過期，戰敗後仍可送出輸入**
   
   **位置：** `runtime/controller.py:140、208`；`runtime/executor.py:98–109`
   
   **問題／情境：** deadline 從「決策完成」才開始計算，而非來源幀時間；executor 也不驗證 `precondition` 或目前畫面。截到可操作畫面後，OCR／catalog 載入耗時，期間遊戲轉入戰敗或其他對話框，只要視窗幾何與前景不變，舊座標仍會送出。現有戰敗檢查只保護已觀察到的幀。
   
   **修法：** deadline 綁定來源幀時間；耗時決策後重新截圖，核驗戰敗、彈窗與目標證據，不符就丟棄動作重新決策。

2. **高｜使用者接管不是派送層閘門，暫停後仍可能輸入**
   
   **位置：** `runtime/pause.py:36–42`；`runtime/controller.py:197–213`；`runtime/dispatcher.py:111–138`
   
   **問題／情境：** `_act()` 檢查 paused 後，使用者才接管，`takeover()` 只釋放按鍵，不阻止已提交動作。拖曳期間接管也只會放開左鍵，後續 20 段滑鼠移動仍繼續；click 的 move 與 down 之間也沒有再次核驗 guard。
   
   **修法：** 將暫停狀態／世代加入派送層的可恢復閘門，每次 move、down 前都核驗；接管使既有動作失效，只有明確 resume 才開放新動作。

3. **高｜拖曳途中失去前景或視窗移動，仍繼續送座標**
   
   **位置：** `runtime/dispatcher.py:123–138`
   
   **問題／情境：** drag 只在起點呼叫 guard，後續分段只查 `_stopped`。其他程式搶到前景，或遊戲視窗在拖曳途中移動時，仍會向舊螢幕位置移動滑鼠，可能作用於其他視窗。
   
   **修法：** 每次 down 與分段 move 前重新執行 guard；核驗失敗立即中止並釋放持有鍵。

4. **高（待確認）｜付費貨幣彈窗的禁止輸入規則不是全域優先**
   
   **位置：** `workflows/mirror.py:48–51、75–77`；`workflows/shop.py:143–155`
   
   **問題／情境：** 頂層只有 `scene == "popup"` 才優先處理 `popup.use_lunacy`。若彈窗被辨識為 `mirror_menu`，背後仍命中 `shop.leave`，會進入 `confirm_leave()` 點通用 Confirm；該函式沒有付費貨幣防護。是否能出現這個辨識組合，需要場景規則確認。
   
   **修法：** 在 controller／頂層路由最前面，依付費貨幣證據直接停止，不依賴主要場景名稱；通用確認還應要求對話框自身的明確語意證據。

5. **高｜購買確認未核對商品，可能買到 Replace Skill**
   
   **位置：** `workflows/shop.py:220–224、263–270`；`perception/shop.py:97`
   
   **問題／情境：** 貨架辨識得到已知飾品後，只要點擊後出現 `shop.purchase`，就直接確認。貨架重排／淡入造成座標落到 Replace Skill 時，仍會把該對話框當成預定飾品購買；`gift_id is None` 的過濾只保護原始 OCR 清單，不能保護實際點到的商品。
   
   **修法：** 確認框重新辨識商品種類、名稱、價格，與 pending 項目一致才購買；明確排除 Replace Skill，讀不到則停止。

6. **高｜輸入例外後可能留下按住狀態，外層沒有保證釋放**
   
   **位置：** `runtime/dispatcher.py:73–78、113–118、124–129、161–168`；`dev_run.py:160–166`
   
   **問題／情境：** mouse down 部分成功後拋出例外，click 沒有 `finally` 釋放；drag 的 down 也在 `try` 外。executor 將 `OSError` 轉成可重試拒絕，持有狀態可能留到下一動作。若後續 workflow／OCR 再拋例外，外層只 `close()`，而 `close()` 不 halt／release。
   
   **修法：** 將 down 包進保證釋放的 `try/finally`；送出結果不明時先停止並釋放。controller 外層與 dispatcher close 都須保證安全清理。

7. **中｜正常完成也取消共用 token，`--runs` 永遠無法連跑第二輪**
   
   **位置：** `runtime/controller.py:286–289`；`dev_run.py:79–83、113、155–161`
   
   **問題／情境：** 第一輪 `Finished("run_end_done")` 會呼叫 `_finish(COMPLETED)`，同時 cancel token 並 halt backend。`run_loop()` 接著看到 cancelled 就退出；即使移除該判斷，下一輪仍使用已停止的 token／backend。
   
   **修法：** 區分單輪正常完成與整體緊急停止；正常完成不能鎖死整個連跑 session。F10 的 session 停止狀態則必須持續保留，不能在換輪時清除。

8. **中｜正常連買商品會被短循環監控誤判為卡死**
   
   **位置：** `runtime/progress.py:28、73–83`；`workflows/shop.py:263–270`
   
   **問題／情境：** 若購買飾品正常經過 `shop → gift_get → shop`，`gift_get` 已豁免；但若確認框／其他正常流程被辨識成非豁免的交替場景，例如 `shop → popup → shop`，三次就會停止。**實際場景序列待確認。** 監控只比較場景，完全不看 Cost、已購商品或節點進度，無法分辨有進展的循環。
   
   **修法：** 以已驗證的購買、資源變化或節點推進重置循環歷史，而非單純增加場景豁免。

9. **中｜進入治療頁時，即使 `shop_heal=False` 仍會治療**
   
   **位置：** `workflows/mirror.py:80–81`；`workflows/shop.py:114–116、274–280`
   
   **問題／情境：** `_wants_heal()` 只限制從貨架開啟治療頁；若啟動時就在 rest，或使用者接管後停在治療選項頁再繼續，`_rest()` 會直接點全體治療，違反不治療共識。
   
   **修法：** 在 `_rest()` 也強制檢查禁止治療；只允許有明確證據的返回操作，否則停止。若不治療是硬性共識，設定也不應能繞過。

10. **中｜恢復時保留舊商品／卡片座標，且漏重設部分 workflow**
    
    **位置：** `workflows/mirror.py:40–42`；`workflows/shop.py:110–111`；`workflows/gift_get.py:84–99、116–117`
    
    **問題／情境：** `MirrorWorkflow.on_resume()` 沒呼叫 map、theme_pack、gift_get 的重設；shop 也刻意保留舊 `_plan`。使用者暫停期間刷新貨架或換了選卡頁，恢復後的新幀仍可能搭配舊卡名／舊座標操作。
    
    **修法：** 恢復時使所有畫面衍生的座標、候選與 pending 操作失效，重新辨識；已花費的刷新預算等不可逆紀錄則保留並核對。

11. **中｜主題包讀不到名稱時直接選最左，繞過黑名單**
    
    **位置：** `workflows/theme_pack.py:104–105、134–147`；`config/schema.py:25`
    
    **問題／情境：** 等待十次後，即使設定了 Automated Factory 黑名單，仍會走 `pick_pack(None, ...)` 選第一張；該張可能正是禁止主題。另 `Settings()` 的預設黑名單為空，與共識不符；實際 profile 是否補上未提供。
    
    **修法：** 有禁止主題時，不可用無名稱 fallback；無法排除黑名單就停止。將共識預設值放入 schema，並對不確定名稱採保守處理。

12. **中｜飾品選卡狀態可能跨次沿用；OCR 的零需求也會觸發例外**
    
    **位置：** `workflows/gift_get.py:69–72、84–100`；`workflows/mirror.py:94–95`
    
    **問題／情境：** `_cards` 只有在呼叫該 workflow 且走到非選卡分支時才清除；若選卡後直接離開 `gift_get`，下一次選卡可能沿用上一次的 `_cards/_order/_attempts`。此外 OCR 若讀成 `0/0`，`pick_by_names(..., n=0)` 回空清單，`choices[0]` 直接 `IndexError`。
    
    **修法：** 按每次選卡畫面的進入／離開重設狀態，並核對卡片指紋；使用計數前驗證 `1 <= need <= 卡片數`，空 choices 回明確 Stop。

13. **中｜地圖等待／拖曳預算跨節點累積，穩定位置也沿用**
    
    **位置：** `workflows/map.py:38–41、55–71`；`workflows/mirror.py:71–74、90–91`
    
    **問題／情境：** map workflow 同一輪共用，但成功離開地圖後沒有重設。前一節點已用掉兩次拖曳，後一層遇到被遮住的節點就無法恢復；若候選剛好與舊 `_last_pick` 同座標，也會跳過新畫面的兩幀穩定確認。
    
    **修法：** 在確認節點移動完成／重新進入地圖時重設局部等待與拖曳預算，並清掉位置穩定證據。

14. **中｜開局飾品以「已嘗試點擊」當作「已選中」**
    
    **位置：** `workflows/init_gift.py:65–72`
    
    **問題／情境：** 每次點擊前 `_picked += 1`，後置條件只要求仍在 init_gift。動畫吃掉點擊時，OCR 仍是 `0/2`，但程式會改點下一列；三列試完後即使計數仍不足，也會直接 Confirm。
    
    **修法：** 分開記錄嘗試次數與實際選取狀態；以新幀計數增加／選取標記驗證，不足不得 Confirm。同一列重試需有上限且確認未選取。

15. **中｜事件同時有收益與傷害時，傷害被直接抹除**
    
    **位置：** `perception/event.py:54–55`；`workflows/event.py:56–64`
    
    **問題／情境：** `negative = ... and not gains` 使任何含 gain／heal 的敘述都不算負面。未知事件選項若是「Gain …; take damage …」，便可能被當作無判定正面結果，優先於安全選項。
    
    **修法：** 收益與負面效果獨立記錄；無判定正面優先級必須排除明確負面效果，混合結果另外評估。
---

## 裁決（Claude Opus，2026-12-03）

| # | 裁決 | 處理 |
|---|---|---|
| 7 | **屬實**（Controller._finish 正常完成也鎖存 cancel、halt 輸入 → `--runs` 第二輪必停） | 已修：每輪新的 token／輸入派送／暫停；F10 另鎖存 session_stop |
| 9 | 屬實 | 已修：`shop_heal=False` 時治療選項頁只按返回 |
| 10 | 屬實（map／theme_pack／gift_get 未在 on_resume 重設） | 已修 |
| 11 | 屬實 | 已修：有黑名單且讀不到卡名 → Stop，不盲拖 |
| 12 | 屬實（0/0 → IndexError） | 已修：空選擇 → Stop |
| 13 | 屬實 | 已修：點節點後重算等待／拖曳預算 |
| 5 | 合理 | 已修（06f3ad0）：確認框標題須為 E.G.O Gift、商品名須對上預定項目；讀不到等候後停 |
| 14 | 部分屬實（init_gift 以 OCR 計數為主，fixed count 只是讀不到時的退路） | 已修（7f918b1）：三列點完仍不足 → Stop |
| 15 | 合理 | 已修（789ec4f）：收益不再抹掉負面（Damage Up 除外） |
| 2、3、6 | 屬實 | 已修（4593943、9d57945）：拖曳每段與 down 前都跑 guard、guard 含暫停；click／drag 一律保證放開左鍵 |
| 1 | 合理（決策耗時期間畫面變化；商店 OCR 實測最長 11 秒，不能單純把 deadline 綁幀時間） | 已修（1c8f0b1）：截圖到決策完成超過 2 秒就重看；戰敗即停、場景已換則作廢重新決策 |
| 4 | 屬實 | 已修（50aca86）：任何場景看到 popup.use_lunacy 立即 Stop(RESOURCE_SHORT) |
| 8 | 推測，實機未見 | 暫不處理 |
