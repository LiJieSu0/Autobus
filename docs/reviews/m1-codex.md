僅依提供的 diff 靜態審查；未讀檔、執行指令或測試。以下路徑皆相對於 `src/limbus_auto/`。

1. **高｜`runtime/executor.py:34`、`platform/windows/input.py:109` — 停止閘門與送出輸入之間有競態**
   - **問題：** cancel 只在 `_verify()` 開頭檢查；實際取得 backend 鎖並送出時不再檢查，也未與停止流程同步。
   - **失敗情境：** 動作通過驗證後暫停執行；F10 完成 cancel 與 `release_all()`；原動作恢復後仍送出點擊或按鍵。等待 backend 鎖的動作也會如此。
   - **修法：** 將停止狀態與輸入派送整合至共用同步機制，在取得派送權後再次檢查；停止後禁止新的 move／down，僅允許必要的 up。單純多加一次無鎖檢查仍有競態。

2. **高｜`platform/windows/input.py:121` — 按鍵釋放失敗後遺失持有狀態**
   - **問題：** `press_key()` 無論 key-up 是否成功，都在 `finally` 移除 `_held_keys`。
   - **失敗情境：** key-down 成功、key-up 的 `SendInput` 失敗；按鍵仍按住，但後續 F10 的 `release_all()` 已無從得知。
   - **修法：** 僅在確認 key-up 成功後移除持有狀態；異常時嘗試補送 up，若仍失敗就保留狀態供後續清理。

3. **高｜`platform/windows/input.py:130` — `release_all()` 取得鎖失敗仍操作共享狀態**
   - **問題：** `acquire(timeout=0.05)` 回傳 False 後，仍讀寫持有集合並送出釋放事件；釋放失敗也直接清除狀態。
   - **失敗情境：** 點擊執行緒設定 `_left_down=True` 後被延遲；停止執行緒逾時後先送 up 並清旗標；點擊執行緒恢復後才送 down。若後續 up 失敗，便留下無法追蹤的按住狀態。
   - **修法：** 不得在取鎖失敗後進入臨界區。以單一輸入派送執行緒或統一狀態機協調停止與釋放，並保留釋放失敗的狀態。

4. **高｜`platform/windows/hotkeys.py:150` — 缺少指標寬度的 Win32 宣告**
   - **問題：** `GetModuleHandleW` 未設 `restype`，預設以 32 位元 `c_int` 接收 HMODULE；`UnhookWindowsHookEx` 也未宣告 HHOOK 參數。
   - **失敗情境：** 64 位元程序中的模組 handle 被截斷，導致 hook 安裝失敗；解除 hook 時也可能因 handle 轉換錯誤而失敗。
   - **修法：** 在使用前完整宣告 `GetModuleHandleW(LPCWSTR) -> HMODULE`、`UnhookWindowsHookEx(HHOOK) -> BOOL`，並檢查回傳值。

5. **高｜`platform/windows/hotkeys.py:151` — hook 安裝失敗仍回報服務已就緒**
   - **問題：** `h_kb`、`h_ms` 為 NULL 時沒有記錄錯誤，仍設定 ready；`start()` 也忽略 `Event.wait()` 是否逾時，只檢查熱鍵註冊錯誤。
   - **失敗情境：** F10 成功註冊但接管 hook 失敗，呼叫端仍開始自動化；真人滑鼠／鍵盤輸入完全不會觸發接管。
   - **修法：** 兩個執行緒都回報明確初始化結果；任一必要功能失敗或逾時就清理已啟動資源並拒絕啟動。

6. **高｜`runtime/executor.py:50`、`:60` — 幾何版本驗證與座標取得使用不同快照**
   - **問題：** 驗證 `geometry_version()` 後，`_to_screen()` 又呼叫 `geometry()`，但不再核對新版本。
   - **失敗情境：** 視窗在兩次呼叫間被移動或縮放；舊影像產生的意圖通過檢查，卻使用新幾何送出。前景檢查後若切換視窗，按鍵也可能送到其他程式。
   - **修法：** 一次取得包含 HWND、幾何與版本的快照，以同一快照轉換座標；在派送邊界重新檢查版本與前景。OS 前景切換無法靠 Python 鎖完全消除，應明確限制保證範圍。

7. **高｜`runtime/executor.py:35`、`:54` — 非法動作種類及越界座標可變成實際點擊**
   - **問題：** 所有不是 KEY、MOVE 的種類都落入 `click()`；座標僅檢查是否存在，沒有檢查有限值或客戶區範圍。dataclass 型別註記不會提供執行期驗證。
   - **失敗情境：** 反序列化傳入字串 `"move"` 而非 Enum，`is` 判斷失敗後變成點擊；負值或超大座標則可能點到遊戲外其他視窗。
   - **修法：** 明確驗證／轉換 `ActionKind`，未知值一律拒絕；驗證座標為有限數值且位於 base 範圍，並確認取整後仍在客戶區內。

8. **中｜`dev.py:36`、`:46`、`platform/windows/capture.py:12` — 影像與幾何版本沒有綁定**
   - **問題：** `smoke()` 先讀幾何、再截圖、最後另讀版本；`CaptureResult` 不攜帶截圖對應的 HWND／幾何／版本，`Frame` 也不驗證尺寸一致。
   - **失敗情境：** 截圖期間視窗縮放，得到舊幾何、新影像、最新版本的 Frame；座標轉換錯誤，版本檢查卻可能通過。
   - **修法：** 截圖前後核對視窗身分與幾何，不一致就丟棄重截；將確認過的快照隨影像回傳，並驗證 `raw.shape` 與幾何尺寸。

9. **中｜`platform/windows/window.py:104`、`:118` — 視窗換代不會必然更新版本**
   - **問題：** `_version` 只比較 `ClientGeometry`，沒有包含 HWND 或視窗實例身分；`find()` 更換 HWND 也不使舊版本失效。
   - **失敗情境：** 遊戲重啟，新視窗具有相同位置、尺寸與 DPI，舊視窗的動作意圖仍能通過版本檢查。
   - **修法：** 視窗重新綁定時增加 generation，將其納入 Frame 與動作驗證；必要時包含程序身分以處理 HWND 重用。

10. **中｜`platform/windows/hotkeys.py:79`、`:91` — 啟停流程缺乏生命週期同步**
    - **問題：** 啟動失敗沒有清理另一執行緒；`stop()` 忽略投遞結果及 join 是否逾時，仍清除追蹤資料；再次啟動也沒有重設 ready／錯誤或禁止重複啟動。
    - **失敗情境：** callback 阻塞使 join 逾時，服務仍存活卻失去追蹤；再次 `start()` 建立另一組執行緒。初始化期間停止也可能在訊息佇列建立前投遞失敗。
    - **修法：** 建立受鎖保護的生命週期狀態；先建立訊息佇列再公布 ready；啟動失敗完整回收，確認執行緒退出後才清除參照。

11. **中｜`platform/windows/capture.py:51` — GDI 資源配置失敗時會漏清理**
    - **問題：** cleanup 的 `try/finally` 在 `GetWindowDC()`、`CreateDCFromHandle()`、`CreateCompatibleDC()`、`CreateBitmap()` 全部完成後才開始。
    - **失敗情境：** GDI 資源不足，後面的建立操作拋例外；前面已取得的 DC 沒有釋放，反覆截圖會持續洩漏。
    - **修法：** 每取得一項資源就立即登記清理，使用巢狀 `try/finally` 或 `ExitStack`；保留並還原先前選入的 bitmap，再刪除自建物件。

12. **中｜`platform/windows/dpi.py:4` — 實際未設定宣稱的 Per-monitor v2，且忽略設定失敗**
    - **問題：** `SetProcessDpiAwareness(2)` 設定的是 per-monitor v1；其 HRESULT 失敗不會自動變成這裡捕捉的例外。
    - **失敗情境：** 程序已被其他元件設為 DPI unaware／system aware，設定遭拒卻繼續執行；混合縮放螢幕上，視窗幾何與截圖／輸入座標可能不一致，具體表現**待驗證**。
    - **修法：** 透過 manifest 或正確宣告的 `SetProcessDpiAwarenessContext` 設定 PMv2，且必須在相關初始化前執行；檢查結果與實際 awareness，不能把所有失敗視為成功。

13. **中｜`diagnostics/trace.py:47` — 重複 dump 留下過期影格，污染 replay**
    - **問題：** 每次 dump 更新 `info.json`，卻不移除先前 dump 已落地、目前不在環形緩衝中的 PNG；`DirectoryCapture` 會讀取目錄內所有 PNG。
    - **失敗情境：** 第一次 dump 寫入 1–30 幀，第二次寫入 31–60 幀；metadata 只列 31–60，但 replay 實際播放 1–60。
    - **修法：** 每次 dump 使用獨立快照目錄，或讓 replay 依 manifest 的影格清單讀取；並檢查 `cv2.imwrite()` 成功與否。

14. **低｜`imaging/frame.py:73` — 完全位於左／上方的 ROI 會變成非空切片**
    - **問題：** 結束索引只限制上界，沒有限制下界；負數索引被 NumPy 解讀為從影像尾端計算。
    - **失敗情境：** 1920×1080 原圖呼叫 `raw_roi((-100, 0, 50, 50))`，應為空區域，實際卻取得 `raw[0:50, 0:-50]`，讓 OCR 處理大塊無關畫面。
    - **修法：** 起訖索引都夾限至 `[0, width/height]`，並在終點不大於起點時回傳空 ROI。