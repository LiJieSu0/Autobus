# Limbus Company 普通鏡牢（Normal MD）主題包研究

研究日期：2026-12-04。**重要警告：網路上幾乎沒有針對「普通難度＋當季」的主題包社群評價**（Reddit 搜不到、Steam 指南多為舊季且多次 HTTP 429 抓不到、中日韓搜尋無結果）。下表大部分判斷是依 wiki 事實（版型、波數、Boss 池、事件包性質）加上少量舊季社群提醒與本機實測推論，信心度多為「低」，請當作啟發式排序而非定論。

## 1. 摘要

- **當季**：Mirror of Sisyphe（第 8 季），2026-10-15 起，取代 Mirror of Names and Spiders。（S1、S2）
- **Normal 規則**：5 層；通關 Canto II 解鎖；每層開頭提供 3 個主題包（起手 Buff 可到 5 個），有 1 次免費刷新（Interstellar Travel 可到 5 次）；可花星光（Starlight，首次 20、之後每次 +10，沒進過的包 +50%）指定搜尋特定主題包。每層 Boss 後 Normal 只選 1 個 Mounting Trial。（S1）敵人等級 65（wiki 寫 Sinner 固定 65；limbuscompany.tools 寫 60，兩者不一致，S4）。
- **主題包池**：wiki「Theme Packs」頁列出 Normal 共 55 個（S3）。Damage Type / Sin Affinity / Status Keyword 類包只在 Hard。大多數非劇情包與 Names and Spiders 同版型同 Boss、機制不變（S1）。
- **catalog 差異**：catalog 54 個；wiki 的 55 個中，catalog 缺 **Nocturnal Sweeping BokGak**（其餘對得上）。
- **catalog 資料錯誤**（建議修）：`the_wedge_in_the_wake_of_dawnbreak` 的 `page` 欄位寫成 "The Dusk of Amber Theme Pack"，且 `bosses` 空白。wiki 實際（S-W1）：第 10 次 Walpurgisnacht（Season 8）新增，F5，固定 4 節點（2 個 Abnormality 事件、商店、Boss），**Boss 為 3 波**：W1 Salvador / Yuna / Philip（Dawn Office）；W2 Oscar / Pameli / Pamela（Wedge Office）＋Philip；W3 Volatile Effloresced E.G.O::Waxen Pinion。`nocturnal_sweeping` 的 `bosses` 空白，wiki 為 3 波 The City's Sweepers（A/B/C/D）。`the_dusk_of_amber` wiki 的 infobox 寫 4 節點、版型段寫 6 節點，兩者矛盾。
- **對自動戰鬥（只靠 P 勝率）的危險因素**（推論，來源為 wiki 版型 + 舊季社群提醒）：
  1. **多波／固定版型的 Boss**（Wedge 3 波、Nocturnal Sweeping 3 波、Hatred and Despair 與 Line 系同型）——需要換人、集火、處理機制，勝率自動戰鬥最容易崩。
  2. **Risky Combat（風險戰）節點**：Dusk of Amber、Full-Stopped by a Bullet 固定版型含 2 個 Risky Combat，消耗大。
  3. **活動／後期章節包**：note.com 舊指南（S5）直接建議 F5 避開活動包，因為會帶後面章節的敵人；一般包則「仍有麻煩 Boss」。
  4. **Boss 機制特殊**：S5 提到 Kim（Distorted Bamboo-hatted Kim）會被麻痺與沉沒強化。Steam 舊討論（S7，2024-03）說 Faelantern、Santa(ta)、Kim 很好打（低 stagger、驕傲弱點、可靠勝率）。
- **本機實測**：F5 Wedge 敗北（R1）；F1-F4 選 Faith & Erosion、The Unloving、The Unconfronting、Timekilling Time 皆通過。使用者黑名單：Automated Factory。
- **實務建議**：F5 若三選一出現「避開」包，先用免費刷新；仍不行再考慮星光指定搜尋。活動期間該活動包會保證出現在選項中（S5，舊季）——Wedge 屬第 10 次 Walpurgis（2026-11-12～11-26，領獎到 12-03），活動結束後可能不再保證出現，但仍在 55 包池內。

## 2. 全部 54 個 catalog 主題包

來源代號見第 5 節。「P」＝該包 wiki 頁 `https://limbuscompany.wiki.gg/wiki/<Pack_Name>_Theme_Pack`。「層」為 catalog 的 Normal 樓層。

| id | 名稱 | 層 | 評價 | 理由 | 來源 | 信心 |
|---|---|---|---|---|---|---|
| a_certain_world | A Certain World | 4,5 | 中性 | 一般包，Boss 池 Nelly，無社群評價 | S2 | 低 |
| addicting_lust | Addicting Lust | 4,5 | 中性 | 一般包，Boss 池 So That No One Will Cry / Fairy-Long-Legs，無資料 | S3 | 低 |
| automated_factory | Automated Factory | 1,2 | 避開 | 使用者黑名單；Boss 池 Hurtily / Clippity。同 Boss 也出現在 to_be_crushed、vain_pride | 使用者指示, P | 高（使用者決定） |
| charm_wander_doubt | Charm, Wander, Doubt | 4,5 | 中性 | 池含 Faelantern（S7 說很好打）也含 Shock Centipede / Wayward Passenger / Ebony Queen's Apple，平均無明顯偏向 | S2, S7 | 低 |
| crawling_abyss | Crawling Abyss | 4,5 | 中性 | 一般包，無評價 | S2 | 低 |
| crushers_breakers | Crushers & Breakers | 5 | 中性 | 池 Brazen Bull - Tearful / Blubbering Toad，無評價 | S3 | 低 |
| degraded_gloom | Degraded Gloom | 4,5 | 中性 | 無評價 | S3 | 低 |
| devoured_gluttony | Devoured Gluttony | 4,5 | 中性 | 池含 Faelantern，其餘 Ambling Pearl / Fairy Gentleman 無資料 | S3, S7 | 低 |
| dregs_of_the_manor | Dregs of the Manor | 3 | 中性 | 6 節點一般包，Boss Josephine / Hindley / Dead Rabbits Boss | S2 | 低 |
| emotional_craving | Emotional Craving | 3 | 中性 | F3 限定，無資料 | S3 | 低 |
| emotional_flood | Emotional Flood | 3 | 中性 | 同上 | S3 | 低 |
| emotional_indolence | Emotional Indolence | 3 | 中性 | 同上 | S3 | 低 |
| emotional_judgment | Emotional Judgment | 3 | 中性 | 同上 | S3 | 低 |
| emotional_repression | Emotional Repression | 3 | 中性 | 池含 Santata（S7 說簡單、可磨），其餘無資料 | S3, S7 | 低 |
| emotional_seduction | Emotional Seduction | 3 | 中性 | Boss Papa Bongy（S7 一位玩家說比 Kim 難，僅單一意見） | S7 | 低 |
| emotional_subservience | Emotional Subservience | 3 | 中性 | 池含 Faelantern，其餘無資料 | S3, S7 | 低 |
| faith_erosion | Faith & Erosion | 1,2 | 推薦 | 本機 F1-F2 通過；Boss 為單一怪物系 Four-Legged Beast / Slithering Inquisitor；早期低層風險低 | R1, S2 | 低 |
| falling_flowers | Falling Flowers | 3 | 中性 | 池含 So That No One Will Cry / Drifting Fox / Dongbaek E.G.O::Spicebush，無資料 | S2 | 低 |
| flat_broke_gamblers | Flat-broke Gamblers | 1,2 | 中性 | 早期層，Boss Aida，風險低但無評價 | S2 | 低 |
| full_stopped_by_a_bullet | Full-Stopped by a Bullet | 4 | 避開 | 固定版型含 2 個 Risky Combat；敵人為 Gear Worshipper 系；gift 偏 Pierce/Poise，與我方 Charge/Tremor/Bleed 不合 | P | 低 |
| hatred_and_despair | Hatred and Despair | 3,4 | 避開 | 固定 4 節點，單一 Boss The Knight of Despair，版型同 Long Battle；Hard 也在 F3-4，Normal 難度與 Hard 差異不明。gift 涵蓋多種關鍵字 | P | 低 |
| hells_chicken | Hell's Chicken | 2 | 推薦 | 舊季日文指南（S5）稱為 F2 最穩選擇：事件格幾乎必得 1-2 個 3 階 gift；Boss Papa Bongy（S7 有玩家說偏難，但 F2 敵人弱） | S5, S7 | 中 |
| insignificant_envy | Insignificant Envy | 4,5 | 中性 | 無資料 | S3 | 低 |
| lake_world | Lake World | 2 | 中性 | 舊 Steam 指南（Wuthering 季，Ritornello 難度）列為「小心」；Normal F2 影響小 | Steam 3237308577（摘自搜尋結果，未能開頁） | 低 |
| lcb_regular_check_up | LCB Regular Check-up | 5 | 避開 | 活動／後期包（S5 建議 F5 避開）；Boss Distorted Hohenheim，增援含 Censored L3 Agents 與 Peccatulum（Class 2-3）；Burn/Rupture 向 gift | P, S5 | 低 |
| miracle_in_district_20 | Miracle in District 20 | 4 | 中性 | limbuscompany.tools 標為 Hard 系（意義不明）；Boss Manager Gnome。偏謹慎 | S4 | 低 |
| mnestic_experience | Mnestic Experience | 5 | 避開 | 活動包，F5 限定；Boss Imagined Im Gyeong-eop，增援含 Blade Lineage Salsu、N Corp. Class 2 Staff；S5 建議 F5 避開活動包 | P, S5 | 低 |
| murder_on_the_warp_express | Murder on the WARP Express | 4,5 | 中性 | 活動包，Boss Cassetti＋Bloodbag 系增援；F4 可、F5 偏謹慎 | P, S5 | 低 |
| nagel_und_hammer | Nagel und Hammer | 1 | 中性 | F1 低風險，Boss Guido | S2 | 低 |
| nest_workshop_and_technology | Nest, Workshop, and Technology | 1,2 | 中性 | 早期層 | S3 | 低 |
| nocturnal_sweeping | Nocturnal Sweeping | 5 | 避開 | F5 限定、5 節點，Boss 為 3 波 The City's Sweepers（A/B/C/D）＋Heishou Mao 與 Middle 小兄弟 Miniboss；事件失敗會直接開戰；tools 站標 Hard 系 | P, S4 | 中 |
| piercers_penetrators | Piercers & Penetrators | 5 | 中性 | 舊 Steam 指南（Wuthering 季）列為「小心」；池 King Trash Crab / Drenched Gossypium | S2, Steam 3237308577 | 低 |
| pilgrimage_of_compassion | Pilgrimage of Compassion | 4,5 | 中性 | wiki 標為限時活動（2025-09-25～10-23，頁面註記 removed content），目前在 55 包池內是否出現需確認；Boss Mayors, the Yearning Flotsam，Sea Terror 敵人 | P, S3 | 低 |
| repressed_wrath | Repressed Wrath | 4,5 | 中性 | 池 Skin Prophet / Brazen Bull / Ardor Blossom Moth，無評價 | S3 | 低 |
| s_e_a | S.E.A. | 2 | 中性 | F2 King Trash Crab，低層風險低 | S2 | 低 |
| slicers_dicers | Slicers & Dicers | 5 | 中性 | 池含 Distorted Bamboo-hatted Kim（S5：麻痺／沉沒會強化他）、The Barber、Wayward Passenger | S5 | 低 |
| spring_cultivation | Spring Cultivation | 5 | 避開 | F5 限定、固定 5 節點；Boss Wei（Heishou-1247）；wiki 列 26 種敵人；tools 站標 Hard 系；gift 偏 Burn/Tremor/Rupture/Slash 並綁站位 | P, S4 | 中 |
| storefront_campout | Storefront Campout | 3,4 | 中性 | 7 節點長版型，Boss Sous Chef / Annette | S2 | 低 |
| tearful_things | Tearful Things | 4,5 | 中性 | 無評價；池 Fairy Gentleman / Shock Centipede / Brazen Bull | S2 | 低 |
| the_dusk_of_amber | The Dusk of Amber | 4,5 | 避開 | 第 8 次 Walpurgis 固定版型，含 Risky Combat 與 Abnormality 戰，Boss BunBun [Juicy Squeezer - Orange]＋BongBong；活動包 | P | 低 |
| the_forgotten | The Forgotten | 1 | 中性 | F1 低風險 | S2 | 低 |
| the_noon_of_violet | The Noon of Violet | 4 | 避開 | 固定 6 節點，含 2 個 Abnormality 戰；Boss Grant Us Love；活動包。gift 含 Bleed/Charge 但有風險 | P | 低 |
| the_outcast | The Outcast | 1 | 中性 | F1 低風險；tools 站標 Hard 系（意義不明） | S2, S4 | 低 |
| the_unconfronting | The Unconfronting | 3 | 推薦 | 本機 F3 通過；單一 Boss Kromer；6 節點一般包 | R1, S2 | 低 |
| the_unloving | The Unloving | 1,2 | 推薦 | 本機 F1-F2 通過；5 節點短版型、單一 Boss Baba Yaga | R1, S2 | 低 |
| the_wedge_in_the_wake_of_dawnbreak | The Wedge in the Wake of Dawnbreak | 5 | 避開 | **本機實測 F5 敗北**；3 波 Boss（Dawn Office → Wedge Office → Waxen Pinion）；固定版型；聯合技／陣營機制；gift 為 Tremor/Pierce/Burn | R1, P(W1) | 高 |
| timekilling_time | Timekilling Time | 4,5 | 推薦 | 本機 F4 通過；gift 涵蓋 Tremor/Bleed/Charge/Burn，與我方關鍵字吻合；Boss The Time Ripper（含 Phase 2）。F5 時改視為中性 | R1, P | 低 |
| to_be_cleaved | To be Cleaved | 2,3 | 中性 | 池含 Faelantern（易）、Fairy-Long-Legs、Alleyway Watchdog | S7 | 低 |
| to_be_crushed | To be Crushed | 2,3 | 中性 | 池含 Hurtily（同 Automated Factory Boss，使用者黑名單包）；留意 | 使用者指示 | 低 |
| to_be_pierced | To be Pierced | 2,3 | 中性 | 池 King Trash Crab / Drifting Fox / Fairy Gentleman | S2 | 低 |
| treadwheel_sloth | Treadwheel Sloth | 4,5 | 中性 | 池 Dream-Devouring Siltcurrent / Drifting Fox | S3 | 低 |
| twining_threads | Twining Threads | 5 | 中性 | F5 限定，Boss Rufo（Ring 陣營）；gift 為 Charge/Bleed/Sinking（符合我方）；增援 Fauvist 學生；無社群難度資料 | P | 低 |
| vain_pride | Vain Pride | 4,5 | 中性 | 池含 Hurtily 與 Kim（S5：麻痺／沉沒強化 Kim） | S5 | 低 |
| yield_my_flesh_to_claim_their_bones | Yield My Flesh to Claim Their Bones | 4,5 | 中性 | Boss Distorted Bamboo-hatted Kim（S5 提醒）；增援 Kurokumo Henchmen / Clan Captain Jun（舊季社群視 Jun 為難敵，S7）；tools 站標 Hard 系 | S4, S5, S7 | 低 |

## 3. 共識清單

**避開（強到弱）**
1. The Wedge in the Wake of Dawnbreak（高，F5 實測敗北＋3 波固定 Boss）
2. Automated Factory（高，使用者黑名單；另 to_be_crushed、vain_pride 池含其 Boss，可降低優先）
3. Nocturnal Sweeping（中，F5 3 波 Sweepers）
4. Spring Cultivation（中，F5 Wei＋26 種敵人，tools 站標 Hard）
5. The Dusk of Amber（低，固定版型含 Risky Combat）
其後：Full-Stopped by a Bullet、The Noon of Violet、Hatred and Despair、Mnestic Experience、LCB Regular Check-up（皆低）

**推薦**
1. Hell's Chicken（中，F2，gift 穩；來源為舊季）
2. Faith & Erosion（低，F1-2，實測通過）
3. The Unloving（低，F1-2，實測通過）
4. The Unconfronting（低，F3，實測通過）
5. Timekilling Time（低，F4，實測通過＋關鍵字吻合）

## 4. 備註：樓層與隊伍關鍵字

- **依樓層選**：F1-F2 敵人弱，幾乎都可選，選 gift 收益好的（Hell's Chicken）。F3-F4 一般包即可。**F5 才需要嚴格排雷**：F5 限定包（Spring Cultivation、Nocturnal Sweeping、Twining Threads、LCB、Mnestic、Wedge、Crushers、Piercers、Slicers）多為固定版型或多波 Boss；舊季 TV Tropes 稱 F5 因屬性膨脹最容易出事（Hard 為主，Normal 參考）。同一個包出現在多層時（如 Timekilling Time F4/F5）只有 F5 Boss 為終點，建議 F4 取用、F5 優先選一般包（Tearful Things、Charm Wander Doubt、Crawling Abyss 等，S5 舊季建議）。
- **Normal 與 Hard 難度差異**：wiki 的 Normal 包頁面多數沒有 Normal 專屬難度註記；tools 站「Hard 標」的語意不明（連 The Outcast / The Unloving 也被標，但你實測通過），不要直接當作「Normal 也危險」。
- **關鍵字（Charge > Tremor > Bleed）**：與 wiki gift 清單吻合的包——Timekilling Time（Tremor/Bleed/Charge）、Twining Threads（Charge/Bleed）、The Noon of Violet（Bleed/Charge，但版型風險）、Hatred and Despair（全關鍵字，但版型風險）、Wedge（Tremor，但已敗北）。Pack 的 gift 池偏向對 EGO 選取有利，但在「只靠 P 自動戰鬥」下，Boss 版型風險優先於關鍵字契合。
- **實務流程**：F5 三選一若出現避開包，先刷新（免費 1 次）；仍無法則在剩下兩個中選「一般包／非活動包」；有星光可考慮指定搜尋。
- **缺口**：多數包的 Boss 機制（是否需手動點選目標）沒有可靠資料。建議用本機 bot 紀錄每個包的實際勝敗，累積後再修正本表（可寫入 themes.json 加 verdict 欄位）。

## 5. 來源

- S1 https://limbuscompany.wiki.gg/wiki/Mirror_of_Sisyphe （第 8 季規則，2026）
- S2 https://limbuscompany.wiki.gg/wiki/List_of_Floor_Themes （各層 Normal/Hard 與節點數；僅讀到 Canto 部分）
- S3 https://limbuscompany.wiki.gg/wiki/Theme_Packs （Normal 55 包清單）
- S4 https://www.limbuscompany.tools/mirror-dungeon （模式表與 Hard 標示；語意不明）
- S5 https://note.com/romsen_1500/n/nbaecdb4cea42 （日文新手指南，舊季；F2 推薦 Hell's Chicken、F5 避開活動包、Kim 提醒）
- S7 https://steamcommunity.com/app/1973530/discussions/0/4298195945332287422/ （2024-03 討論，舊；Faelantern/Santa/Kim 簡單）
- Steam 指南 https://steamcommunity.com/sharedfiles/filedetails/?id=3237308577 （Wuthering 季，舊；只讀到搜尋結果摘要，頁面本身 429 開不了）
- Steam 指南 https://steamcommunity.com/sharedfiles/filedetails/?id=3526253064 （Immortality 季；頁面 429 開不了，僅搜尋摘要：Normal 提供的通常是較簡單的包）
- Wedge 包頁（W1） https://limbuscompany.wiki.gg/wiki/The_Wedge_in_the_Wake_of_Dawnbreak_Theme_Pack
- 其他各包 wiki 頁：`https://limbuscompany.wiki.gg/wiki/<Pack_Name>_Theme_Pack`（Timekilling Time、The Dusk of Amber、Murder on the WARP Express、LCB Regular Check-up、Spring Cultivation、Twining Threads、Mnestic Experience、Pilgrimage of Compassion、Hatred and Despair、Full-Stopped by a Bullet、The Noon of Violet、Nocturnal Sweeping、Yield My Flesh to Claim Their Bones）
- R1：本機實測紀錄（使用者提供）
- 搜尋但無結果：Reddit（無直接命中）、巴哈姆特／NGA／Bilibili（搜尋無命中）、Namuwiki／arca.live（無命中）、Prydwen／Game8／GameWith（無鏡牢主題包評價）。tvtropes ThatOneBoss 回 403。
