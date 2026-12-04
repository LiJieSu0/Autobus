"""事件（Choices 清單）：依 consensus 規則選項。

規則順序：設定手動指定 > 無判定的正面結果 > 結果得到關鍵字飾品（權重>0，高分優先）> 成功率最高的判定 > 避開負面（第一個非負面）。
事件對得上 catalog（events.json）時用 catalog 的結果（outcome／pass_prob）補強；對不上就只靠畫面說明文字（與 catalog 同文）。
全讀不到選項才 Stop(unknown_event) 並把畫面存到 captures/pending/（由 dev_run 的 stop 處理存圖：這裡只回報 detail）。

其他事件頁面（故事頁 SKIP、結果頁 Continue／Proceed、Commence 戰鬥、判定選罪人）也在這裡處理。"""
from __future__ import annotations

from limbus_auto.config.schema import Settings, keyword_weight
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Expect, Stop, Wait
from limbus_auto.perception.event import EventOption, best_sinner, find_event, read_options, read_sinner_rates, squash
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_anchor, click_point

MAX_SKIPS = 40
MAX_PICKS = 6
MAX_SINNER_CLICKS = 2  # 同一個事件最多選幾次（多段選擇）；超過視為卡住
MAX_RESULT_CLICKS = 8
RESULT_TEXT_BOX = (1394.0, 640.0)  # 結果頁右側文字框（live event_result_text_wait_01，base）


def _catalog_outcome(cat_event: dict | None, opt: EventOption) -> tuple[str | None, float | None, dict | None]:
    """在 catalog 事件裡找對應選項 → (outcome, pass_prob, option)。"""
    if not cat_event:
        return None, None, None
    t = squash(opt.title)
    for co in cat_event.get("options", []):
        c = squash(co.get("text", ""))
        if c == t or (len(t) >= 8 and (c.startswith(t[:-1]) or t.startswith(c[:-1]))):
            res = co.get("result")
            outcome = res.get("outcome") if res else None
            prob = (co.get("check") or {}).get("pass_prob")
            return outcome, prob, co
    return None, None, None


def choose_option(options: list[EventOption], cat_event: dict | None, weights: dict[str, int],
                  override: str | None = None) -> tuple[int, str]:
    """回傳 (選項索引, 理由)。options 非空。"""
    info = [_catalog_outcome(cat_event, o) for o in options]
    if override:
        ov = squash(override)
        for i, o in enumerate(options):
            if ov and ov in squash(o.title):
                return i, f"override:{override}"
        if override.isdigit() and 1 <= int(override) <= len(options):
            return int(override) - 1, f"override_index:{override}"

    def kw_score(o: EventOption) -> int:
        if o.keyword is None:
            return -1
        return keyword_weight(weights, o.keyword)

    # 2. 無判定且正面
    sure = []
    for i, (o, (outcome, _, _)) in enumerate(zip(options, info)):
        positive = (outcome == "positive") if outcome else (o.gains and not o.negative)
        if not o.judged and positive:
            sure.append((max(kw_score(o), 0), i))
    if sure:
        s, i = max(sure, key=lambda t: (t[0], -t[1]))
        return i, f"no_check_positive score={s}"
    # 3. 得到關鍵字飾品
    kw = [(kw_score(o), i) for i, o in enumerate(options) if kw_score(o) > 0]
    if kw:
        s, i = max(kw, key=lambda t: (t[0], -t[1]))
        return i, f"keyword_gift score={s}"
    # 4. 成功率最高的判定
    rates = []
    for i, (o, (_, prob, _)) in enumerate(zip(options, info)):
        r = o.rate if o.rate is not None else prob
        if o.judged and r is not None:
            rates.append((r, i))
    if rates:
        r, i = max(rates, key=lambda t: (t[0], -t[1]))
        return i, f"best_rate={r}"
    # 5. 避開負面
    for i, (o, (outcome, _, _)) in enumerate(zip(options, info)):
        if outcome != "negative" and not o.negative:
            return i, "avoid_negative_first_ok"
    return 0, "all_negative_first"


class EventWorkflow:
    def __init__(self, settings: Settings | None = None) -> None:
        self._s = settings or Settings()
        self.notes: list[str] = []
        self.catalog_hits = 0
        self.catalog_misses = 0
        self.on_resume()

    def on_resume(self) -> None:
        self._picks = 0
        self._skips = 0
        self._sinner_clicks = 0
        self._result_clicks = 0
        self._counted = False

    def reset(self) -> None:
        self.on_resume()

    def step(self, view: View):
        if view.scene != "event":
            return Stop(TerminationReason.UNKNOWN, f"event_unexpected_scene:{view.scene}")
        for anchor, why in (("event.commence_battle", "commence_battle"), ("event.proceed", "proceed"),
                            ("event.continue", "continue"), ("event.commence", "commence")):
            act = click_anchor(view, anchor, f"event:{why}",
                               Expect(check=lambda v, a=anchor: not v.has(a), timeout=6.0, description=f"{why}->next"),
                               retryable=True)
            if act:
                self._result_clicks = 0  # 換頁了：結果框點擊次數每頁重算（run 9：自動工廠連續 5 題）
                return act
        if view.has("event.choices"):
            self._result_clicks = 0
            return self._choose(view)
        if view.has("event.check_feature"):
            return self._check(view)
        if view.has("event.result_title") and not view.has("event.skip"):
            return self._advance_result(view)
        if view.has("event.dialog_next") and not view.has("event.skip"):
            return self._advance_dialog(view)
        return self._skip(view)

    def _advance_result(self, view: View):
        """結果頁文字停住、SKIP 變灰、沒有 Continue（live run 8，自動工廠戰中事件）：點一下結果框才會出現 Continue。"""
        self._result_clicks += 1
        if self._result_clicks > MAX_RESULT_CLICKS:
            return Stop(TerminationReason.UNKNOWN, "event_result_stuck")
        # 結果文字可能有好幾段，每點一下前進一段（run 10）；點擊位置每次偏移，避免被進度監控當成同一動作重複
        off = (self._result_clicks % 6) * 12.0
        return click_point((RESULT_TEXT_BOX[0] + off, RESULT_TEXT_BOX[1]), "event:result_text_click",
                           Expect(check=lambda v: True, timeout=1.0, description="result_text_clicked"),
                           retryable=False)

    def _advance_dialog(self, view: View):
        """劇情對話框文字停住、右下出現 ▼、SKIP 變暗（live 12/05 戰中異想體事件）：點 ▼ 前進一段。"""
        self._result_clicks += 1
        if self._result_clicks > MAX_RESULT_CLICKS:
            return Stop(TerminationReason.UNKNOWN, "event_dialog_stuck")
        x, y = view.anchor_center("event.dialog_next")
        off = (self._result_clicks % 6) * 4.0  # 每次偏移，避免被進度監控當成同一動作重複
        return click_point((x - off, y - off), "event:dialog_next_click",
                           Expect(check=lambda v: True, timeout=1.0, description="dialog_next_clicked"),
                           retryable=False)

    def _check(self, view: View):
        """判定頁：選成功率最高的罪人（讀頭像上方的 Very High…Very Low 標籤），之後出現 Commence 才確認。"""
        if self._sinner_clicks >= MAX_SINNER_CLICKS:
            return Stop(TerminationReason.UNKNOWN, "event_check_sinner_not_accepted")
        rates = read_sinner_rates(view)
        pick = best_sinner(rates)
        if pick is None:
            return Wait("event_check_rates_not_visible", 0.8) if self._sinner_clicks == 0 else Stop(
                TerminationReason.UNKNOWN, "event_check_rates_unreadable")
        self._sinner_clicks += 1
        self.notes.append(f"event check: rates={[r.level for r in rates]} -> pick {pick.level} @x={pick.center_x:.0f}")
        return click_point(pick.click, f"event:check_sinner {pick.level} @x={pick.center_x:.0f}",
                           Expect(check=lambda v: v.has("event.commence"), timeout=3.0,
                                  description="sinner_click->commence"), retryable=False)

    def _skip(self, view: View):
        """故事／結果文字播放中：點 SKIP 加速，之後等下一頁（Continue／Proceed／Choices）。
        目標點每次偏移幾 px，避免被進度監控當成「同一動作重複」；總次數有上限。"""
        pt = view.anchor_center("event.skip")
        if pt is None:
            return Stop(TerminationReason.UNKNOWN, "event_unrecognised_page")
        self._skips += 1
        if self._skips > MAX_SKIPS:
            return Stop(TerminationReason.UNKNOWN, "event_skip_stuck")
        if self._skips % 2 == 0:
            return Wait("event_story_playing", 1.5)
        off = (self._skips // 2) * 6.0
        return click_point((pt[0] + off, pt[1]), "event:skip_story",
                           Expect(check=lambda v: True, timeout=1.0, description="skip_clicked"), retryable=True)

    def _choose(self, view: View):
        if self._picks >= MAX_PICKS:
            return Stop(TerminationReason.UNKNOWN, "event_too_many_picks")
        options = read_options(view)
        if not options:
            return Stop(TerminationReason.UNKNOWN, "unknown_event:no_options_read")
        cat, hits = find_event([o.title for o in options])
        if not self._counted:
            self._counted = True
            self.catalog_hits += cat is not None
            self.catalog_misses += cat is None
        idx, why = choose_option(options, cat, self._s.keyword_weights, self._override(cat))
        self._picks += 1
        o = options[idx]
        self.notes.append(f"event[{cat['id'] if cat else 'NOT_IN_CATALOG'}] options={[x.title for x in options]} -> {o.title!r} ({why})")
        return click_point(o.click, f"event:option {idx + 1} {o.title!r} ({why}; catalog={cat['id'] if cat else None})",
                           Expect(check=lambda v: v.scene != "event" or not v.has("event.choices"), timeout=6.0,
                                  description="option->next"), retryable=False)

    def _override(self, cat: dict | None) -> str | None:
        if not cat:
            return None
        return self._s.event_overrides.get(cat["id"]) or self._s.event_overrides.get(cat.get("name", ""))
