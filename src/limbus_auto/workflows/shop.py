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
from limbus_auto.perception.shop import ShelfItem, read_cost, read_heal_price, read_shelf
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_anchor, click_point, left_scene
from limbus_auto.workflows.gift_pick import gift_score

HEAL_ALL_CARD = (1530.0, 510.0)  # 治療面板第 2 張卡「Moderately heal every Sinner」
DEFAULT_HEAL_PRICE = 100
MAX_REST_WAITS = 12
MAX_OPEN_RETRIES = 1


@dataclass(frozen=True)
class BuyDecision:
    item: ShelfItem
    score: int
    reason: str


def plan_purchases(items: list[ShelfItem], cost: int, weights: dict[str, int],
                   exclude: frozenset[str] = frozenset()) -> tuple[list[BuyDecision], list[str]]:
    """回傳 (購買清單，由高分到低分、同分取左／上者；略過理由清單)。累計花費不超過 cost。"""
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
            if s <= 0:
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


class ShopWorkflow:
    def __init__(self, settings: Settings | None = None) -> None:
        self._weights = (settings or Settings()).keyword_weights
        self.notes: list[str] = []  # 決策／核對紀錄（供回報與 trace 補充）
        self.reset()

    def reset(self) -> None:
        self._plan: list[BuyDecision] | None = None
        self._bought: set[str] = set()
        self._cost: int | None = None
        self._pending: BuyDecision | None = None
        self._open_retries = 0
        self._verify: tuple[int | None, BuyDecision] | None = None
        self._healed = False
        self._heal_clicked = False
        self._rest_waits = 0
        self._leave_waits = 0
        self._leave_pt: tuple[float, float] | None = None
        self._heal_price: int | None = None

    def on_resume(self) -> None:
        self._pending = None  # 接管後重新觀察；已規劃的購買清單保留

    # ---- 場景入口 ----
    def step(self, view: View):
        if view.scene == "rest":
            return self._rest(view)
        if view.scene != "shop":
            return Stop(TerminationReason.UNKNOWN, f"shop_unexpected_scene:{view.scene}")
        if view.has("shop.purchase"):
            return self._confirm_purchase(view)
        return self._shelf(view)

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
        if self._plan is None:
            self._survey(view)
        if self._plan:
            self._open_retries = 0
            return self._open_purchase(self._plan.pop(0))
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

    def _open_purchase(self, d: BuyDecision, retry: bool = False):
        self._pending = d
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
        plan, skipped = plan_purchases(items, self._cost, self._weights, frozenset(self._bought))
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
        price = self._heal_price or DEFAULT_HEAL_PRICE
        return self._cost is not None and self._cost >= price

    # ---- 購買確認框 ----
    def _confirm_purchase(self, view: View):
        d, self._pending = self._pending, None
        if d is None:
            return Stop(TerminationReason.UNKNOWN, "shop_purchase_popup_without_pending_item")
        self._verify = (self._cost, d)
        act = click_anchor(view, "shop.purchase", f"shop:purchase {d.item.name_text}",
                           Expect(check=lambda v: not v.has("shop.purchase"), timeout=6.0,
                                  description="purchase->gift_get"), retryable=False)
        return act or Stop(TerminationReason.UNKNOWN, "shop_purchase_button_not_found")

    # ---- 治療面板 ----
    def _rest(self, view: View):
        if view.has("rest.return"):  # 選項頁
            if not self._heal_clicked:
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
