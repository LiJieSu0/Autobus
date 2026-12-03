"""商店：讀 Cost → 辨識貨架 → 買「分數 > 0 且買得起」的飾品（高分優先）→ 有剩錢治療 → 離開。
不按 Refresh、不做合成／強化／出售。每次購買以新幀核對（Cost 減少），結果不明記 uncertain、不重按。

場景：shop（貨架頁；購買確認框也是 shop 場景，以 shop.purchase 判斷）／rest（治療面板）／
mirror_menu +shop.leave（"Leave the shop?" 確認框，由 confirm_leave 處理）。
治療：全體治療（Moderately heal every Sinner，20% HP）永遠存在，所以依共識「全體治療若有」直接選它。
目前讀不到隊伍最大 HP（只有現值），無法判斷「HP 偏低」：有剩錢（買完後 Cost >= 治療價）就治療一次。"""
from __future__ import annotations

from dataclasses import dataclass

from limbus_auto.config.schema import Settings
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Expect, Stop, Wait
from difflib import SequenceMatcher

from limbus_auto.perception.shop import ShelfItem, match_gift_name, norm_name, read_cost, read_heal_price, read_shelf
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_anchor, click_point, left_scene
from limbus_auto.workflows.gift_pick import gift_score

HEAL_ALL_CARD = (1530.0, 510.0)  # 治療面板第 2 張卡「Moderately heal every Sinner」
DEFAULT_HEAL_PRICE = 100
MAX_REST_WAITS = 12
MAX_OPEN_RETRIES = 1
REFRESH_BUTTON = (1496.0, 182.0)  # live run 3 Floor 5 商店：右上「Refresh」（15 Cost）
REFRESH_PRICE = 15
MIN_GIFT_PRICE = 140  # 貨架飾品最低價約 145：低於「刷新＋一件」就不刷
KEYWORD_REFRESH_BUTTON = (1710.0, 182.0)  # 右上「Keyword Refresh」（90 Cost）
KEYWORD_REFRESH_PRICE = 90
# Keyword Refresh 對話框（live 2026-12-02 shop_keyword_refresh_01）：2×5 關鍵字格與底部按鈕
_KW_X = (501.0, 731.0, 962.0, 1193.0, 1422.0)
KEYWORD_POINTS = {
    **{k: (x, 445.0) for k, x in zip(("burn", "bleed", "tremor", "rupture", "sinking"), _KW_X)},
    **{k: (x, 655.0) for k, x in zip(("poise", "charge", "slash", "pierce", "blunt"), _KW_X)},
}
KEYWORD_DIALOG_REFRESH = (1176.0, 840.0)
KEYWORD_DIALOG_CANCEL = (743.0, 840.0)
# 購買確認框（live shop_purchase_popup_01）：標題「Purchase E.G.O Gifts」與黃底商品名
POPUP_TITLE_ROI = (500, 220, 560, 60)
POPUP_NAME_ROI = (505, 530, 270, 130)
POPUP_NAME_MIN_RATIO = 0.6
MAX_POPUP_READS = 3


def refresh_keyword(weights: dict[str, int]) -> str | None:
    """Keyword Refresh 要選的關鍵字：權重最高者（同分取設定檔先列者）；全為 0 回 None。"""
    cands = [(w, -i, k) for i, (k, w) in enumerate(weights.items()) if k in KEYWORD_POINTS and w > 0]
    return max(cands)[2] if cands else None


@dataclass(frozen=True)
class BuyDecision:
    item: ShelfItem
    score: int
    reason: str


def plan_purchases(items: list[ShelfItem], cost: int, weights: dict[str, int],
                   exclude: frozenset[str] = frozenset(), buy_other: bool = False) -> tuple[list[BuyDecision], list[str]]:
    """回傳 (購買清單，由高分到低分、同分取左／上者；略過理由清單)。累計花費不超過 cost。
    buy_other：0 分（非關鍵字）飾品排在關鍵字飾品之後也買（使用者 2026-12-02：錢盡量花完）。
    gift_id 為 None 的項目（例如「Replace X's Skill」換技能）一律不買。"""
    skipped: list[str] = []
    cands: list[tuple[int, int, ShelfItem]] = []
    for i, it in enumerate(items):
        if it.purchased or it.gift_id in exclude:
            skipped.append(f"{it.name_text}:purchased")
        elif it.gift_id is None:
            skipped.append(f"{it.name_text}:not_a_known_gift")
        elif it.price is None:
            skipped.append(f"{it.name_text}:price_unreadable")
        else:
            s = gift_score(it.gift_id, weights)
            if s <= 0 and not buy_other:
                skipped.append(f"{it.name_text}:score={s}")
            else:
                cands.append((s, i, it))
    plan: list[BuyDecision] = []
    left = cost
    for s, _, it in sorted(cands, key=lambda c: (-c[0], c[1])):
        if it.price > left:
            skipped.append(f"{it.name_text}:too_expensive({it.price}>{left})")
            continue
        left -= it.price
        plan.append(BuyDecision(it, s, f"score={s} {it.gift_id} price={it.price}"))
    return plan, skipped


def same_item(popup_name: str, item: ShelfItem) -> bool:
    """確認框商品名與貨架上預定購買的是同一件（gift_id 相同，或名稱相似）。"""
    gid, _ = match_gift_name(popup_name, None)
    if gid is not None and gid == item.gift_id:
        return True
    a, b = norm_name(popup_name), norm_name(item.name_text)
    return bool(a and b) and (a in b or b in a or SequenceMatcher(None, a, b).ratio() >= POPUP_NAME_MIN_RATIO)


class ShopWorkflow:
    def __init__(self, settings: Settings | None = None) -> None:
        self._s = settings or Settings()
        self._weights = self._s.keyword_weights
        self.notes: list[str] = []  # 決策／核對紀錄（供回報與 trace 補充）
        self.reset()

    def reset(self) -> None:
        self._plan: list[BuyDecision] | None = None
        self._bought: set[str] = set()
        self._cost: int | None = None
        self._pending: BuyDecision | None = None
        self._popup_reads = 0
        self._open_retries = 0
        self._verify: tuple[int | None, BuyDecision] | None = None
        self._healed = False
        self._heal_clicked = False
        self._rest_waits = 0
        self._leave_waits = 0
        self._leave_pt: tuple[float, float] | None = None
        self._heal_price: int | None = None
        self._refreshes = 0
        self._settle_after_refresh = False
        self._kw_opened = False
        self._kw_selected = False
        self._others_phase = False
        self._rerollable = 0  # 貨架上未買的飾品格數（刷新只會換掉這些）

    def on_resume(self) -> None:
        # 接管期間貨架可能被刷新／重排：丟掉畫面衍生的計畫與座標，重新辨識（Codex #10）。
        # 已買清單、刷新次數、Keyword Refresh 進度與購買核對（_verify 以 Cost 變化為證）保留。
        self._pending = None
        self._plan = None
        self._popup_reads = 0
        self._open_retries = 0
        self._leave_pt = None
        self._leave_waits = 0

    # ---- 場景入口 ----
    def step(self, view: View):
        if view.scene == "rest":
            return self._rest(view)
        if view.scene != "shop":
            return Stop(TerminationReason.UNKNOWN, f"shop_unexpected_scene:{view.scene}")
        if view.has("shop.keyword_refresh_title"):
            return self._keyword_dialog(view)
        if view.has("shop.purchase"):
            return self._confirm_purchase(view)
        return self._shelf(view)

    def _keyword_dialog(self, view: View):
        keyword = refresh_keyword(self._weights)
        if not self._kw_opened or keyword is None:  # 不是我們開的（或沒有可選關鍵字）：取消
            return click_point(KEYWORD_DIALOG_CANCEL, "shop:keyword_refresh_cancel",
                               Expect(check=lambda v: not v.has("shop.keyword_refresh_title"), timeout=4.0,
                                      description="keyword_cancel->shelf"), retryable=False)
        if not self._kw_selected:
            self._kw_selected = True
            return click_point(KEYWORD_POINTS[keyword], f"shop:keyword_refresh_select {keyword}",
                               Expect(check=lambda v: True, timeout=1.0, description="keyword_selected"),
                               retryable=False)
        self._plan = None
        self._settle_after_refresh = True
        self.notes.append(f"shop: keyword refresh {keyword} (cost={self._cost})")
        return click_point(KEYWORD_DIALOG_REFRESH, f"shop:keyword_refresh {keyword} (cost={self._cost})",
                           Expect(check=lambda v: not v.has("shop.keyword_refresh_title"), timeout=5.0,
                                  description="keyword_refresh->new_shelf"), retryable=False)

    def confirm_leave(self, view: View):
        """"Leave the shop?" 確認框（mirror_menu 場景＋背後 shop.leave）：只點 Confirm。"""
        pt = view.anchor_center("mirror_menu.confirm")
        if pt is None:  # 確認框滑入／淡入中，Confirm 範本還沒對上
            self._leave_waits += 1
            if self._leave_waits > MAX_REST_WAITS:
                return Stop(TerminationReason.UNKNOWN, "shop_leave_confirm_not_found")
            return Wait("shop_leave_confirm_appearing", 0.5)
        prev, self._leave_pt = self._leave_pt, pt
        if prev is None or abs(prev[0] - pt[0]) > 3 or abs(prev[1] - pt[1]) > 3:
            return Wait("shop_leave_confirm_sliding", 0.5)  # 確認框滑入中（y 會變）：位置穩定才點
        return click_point(pt, "shop:leave_confirm",
                           left_scene("mirror_menu", "popup", "shop", "rest", timeout=10.0, description="shop_leave_confirm->map"))

    # ---- 貨架 ----
    def _shelf(self, view: View):
        if self._verify is not None:
            self._check_purchase(view)
        if self._pending is not None:
            # 實機 run 3：剛買完一件後點下一件，貨架只亮框（選取）沒跳購買框 → 同一件再點一次（點貨架不會直接扣錢）
            d, self._pending = self._pending, None
            if self._open_retries < MAX_OPEN_RETRIES:
                self._open_retries += 1
                return self._open_purchase(d, retry=True)
            self.notes.append(f"shop: purchase popup never opened for {d.item.name_text} -> skipped")
        if self._settle_after_refresh:
            self._settle_after_refresh = False
            return Wait("shop_refresh_settling", 1.0)  # 新貨架翻牌動畫：穩定後再辨識
        if self._plan is None:
            self._survey(view)
        if self._plan:
            self._open_retries = 0
            return self._open_purchase(self._plan.pop(0))
        refresh = self._maybe_refresh()
        if refresh:
            return refresh
        if self._s.shop_buy_other and not self._others_phase and self._cost is not None:
            # 刷新用完（或刷了也沒用）才花剩錢買其他飾品：先買掉的格子不會被刷新換掉（live run 4）
            self._others_phase = True
            self._plan = None
            return self._shelf(view)
        if not self._healed and self._wants_heal():
            self._healed = True
            act = click_anchor(view, "rest.heal_sinner", f"shop:open_heal (cost={self._cost} price={self._heal_price})",
                               Expect(check=lambda v: v.scene == "rest", timeout=5.0, description="heal_button->heal_panel"),
                               retryable=False)
            if act:
                return act
        act = click_anchor(view, "shop.leave", "shop:leave",
                           Expect(check=lambda v: v.scene != "shop", timeout=5.0, description="leave->confirm"),
                           retryable=False)
        return act or Stop(TerminationReason.UNKNOWN, "shop_leave_not_found")

    def _maybe_refresh(self):
        """想買的都買完：錢夠就刷新貨架（使用者 2026-12-02：一般 Refresh 最多 N 次）。"""
        if self._cost is None or self._others_phase:
            return None
        if self._rerollable == 0:  # live run 4：貨架只剩已買的飾品時，刷新只換「Replace 技能」格 → 白花錢
            return None
        if (not self._kw_opened and refresh_keyword(self._weights) is not None
                and self._cost >= max(self._s.shop_keyword_refresh_min_cost, KEYWORD_REFRESH_PRICE + MIN_GIFT_PRICE)):
            self._kw_opened = True  # 錢多：先用一次 Keyword Refresh（使用者 2026-12-02）
            return click_point(KEYWORD_REFRESH_BUTTON, f"shop:open_keyword_refresh (cost={self._cost})",
                               Expect(check=lambda v: v.has("shop.keyword_refresh_title"), timeout=4.0,
                                      description="keyword_refresh_button->dialog"), retryable=False)
        if self._refreshes >= self._s.shop_refresh_max:
            return None
        if self._cost < REFRESH_PRICE + MIN_GIFT_PRICE:  # 刷了也買不起
            return None
        self._refreshes += 1
        self._plan = None
        self._settle_after_refresh = True
        self.notes.append(f"shop: refresh {self._refreshes}/{self._s.shop_refresh_max} (cost={self._cost})")
        return click_point(REFRESH_BUTTON, f"shop:refresh {self._refreshes}/{self._s.shop_refresh_max} (cost={self._cost})",
                           Expect(check=lambda v: v.scene == "shop" and not v.has("shop.purchase"), timeout=4.0,
                                  description="refresh->new_shelf"), retryable=False)

    def _open_purchase(self, d: BuyDecision, retry: bool = False):
        self._pending = d
        self._popup_reads = 0
        return click_point(d.item.click, f"shop:open_purchase {d.item.name_text} ({d.reason}){' retry' if retry else ''}",
                           Expect(check=lambda v: v.has("shop.purchase"), timeout=4.0,
                                  description="item_click->purchase_popup"), retryable=True)

    def _survey(self, view: View) -> None:
        self._cost = read_cost(view)
        self._heal_price = read_heal_price(view)
        if self._cost is None:
            self._plan = []
            self.notes.append("shop: cost_unreadable -> buy nothing")
            return
        items = read_shelf(view)
        self._rerollable = sum(1 for i in items if i.gift_id and not i.purchased and i.gift_id not in self._bought)
        plan, skipped = plan_purchases(items, self._cost, self._weights, frozenset(self._bought),
                                       buy_other=self._s.shop_buy_other and self._others_phase)
        self._plan = plan[:1]  # 買到的飾品會被移到貨架尾端、版面位移：一次只買一個，買完重新辨識貨架
        shelf = [f"{i.name_text}[{i.gift_id}|{i.price}]" for i in items]
        self.notes.append(f"shop: cost={self._cost} shelf={shelf} plan={[d.reason for d in self._plan]} skipped={skipped}")

    def _check_purchase(self, view: View) -> None:
        before, d = self._verify
        self._verify = None
        after = read_cost(view)
        price = d.item.price or 0
        if after is not None and before is not None and before - after >= price * 0.9:
            self.notes.append(f"shop: bought {d.item.name_text} verified cost {before}->{after}")
        else:
            self.notes.append(f"shop: UNCERTAIN {d.item.name_text} cost {before}->{after} (not retried)")
        if after is not None:
            self._cost = after
        if d.item.gift_id:
            self._bought.add(d.item.gift_id)  # 不重買（即使「Purchased」標記沒讀到）
        self._plan = None  # 貨架已重排：下一次貨架頁重新辨識＋規劃

    def _wants_heal(self) -> bool:
        if not self._s.shop_heal:  # 使用者 2026-12-02：打完一層會回滿，不需要治療
            return False
        price = self._heal_price or DEFAULT_HEAL_PRICE
        return self._cost is not None and self._cost >= price

    # ---- 購買確認框 ----
    def _confirm_purchase(self, view: View):
        d = self._pending
        if d is None:
            return Stop(TerminationReason.UNKNOWN, "shop_purchase_popup_without_pending_item")
        # 按 Purchase 前核對確認框真的是預定的飾品（Codex 審查 #5：貨架重排時可能點到 Replace Skill 等）
        title = " ".join(l.text for l in view.ocr(POPUP_TITLE_ROI, 0.3))
        name = " ".join(l.text for l in view.ocr(POPUP_NAME_ROI, 0.3))
        if not title or not name:
            self._popup_reads += 1
            if self._popup_reads >= MAX_POPUP_READS:
                return Stop(TerminationReason.UNKNOWN, f"shop_purchase_popup_unreadable:{title!r}/{name!r}")
            return Wait("shop_purchase_popup_settling", 0.6)
        if "gift" not in title.lower() or "skill" in title.lower():
            return Stop(TerminationReason.UNKNOWN, f"shop_purchase_not_a_gift:{title}")
        if not same_item(name, d.item):
            return Stop(TerminationReason.UNKNOWN, f"shop_purchase_item_mismatch:{name}!={d.item.name_text}")
        self._pending = None
        self._verify = (self._cost, d)
        act = click_anchor(view, "shop.purchase", f"shop:purchase {d.item.name_text}",
                           Expect(check=lambda v: not v.has("shop.purchase"), timeout=6.0,
                                  description="purchase->gift_get"), retryable=False)
        return act or Stop(TerminationReason.UNKNOWN, "shop_purchase_button_not_found")

    # ---- 治療面板 ----
    def _rest(self, view: View):
        if view.has("rest.return"):  # 選項頁
            if self._s.shop_heal and not self._heal_clicked:  # 不治療時（預設）就算停在治療頁也只按返回
                self._heal_clicked = True
                return click_point(HEAL_ALL_CARD, "shop:heal_all (Moderately heal every Sinner)",
                                   Expect(check=lambda v: not v.has("rest.return"), timeout=5.0,
                                          description="heal_all->result"), retryable=False)
            act = click_anchor(view, "rest.return", "shop:heal_return",
                               left_scene("rest", description="heal_return->shop"))
            return act or Stop(TerminationReason.UNKNOWN, "heal_return_not_found")
        # 結果頁（Heal again / Leave）：Leave 回商店
        act = click_anchor(view, "shop.leave", "shop:heal_result_leave",
                           Expect(check=lambda v: v.scene != "rest", timeout=5.0, description="heal_leave->shop"))
        if act:
            return act
        self._rest_waits += 1  # 結果頁動畫中 Leave 鈕還沒出現
        if self._rest_waits > MAX_REST_WAITS:
            return Stop(TerminationReason.UNKNOWN, "heal_leave_not_found")
        return Wait("heal_result_settling", 0.8)
