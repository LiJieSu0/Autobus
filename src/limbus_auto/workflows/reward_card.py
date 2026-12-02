"""戰後獎勵卡（Select Encounter Reward Card）：選一張卡 → Confirm。
版面為固定的對話框（live 2026-12-02，1920 基準）：卡片中心 y=430，第 n 張 x=830+310*(n-1)；Confirm (1208,793)。
卡面以 OCR 說明文字分類（E.G.O Gift／Cost／E.G.O Resource／其他），依設定 reward_card_preference 選；
一張都辨識不出就維持第一張（左起）並在 reason 標 fallback。Cancel 絕不點。"""
from __future__ import annotations

from limbus_auto.config.schema import Settings
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Stop, Wait
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_point, left_scene, stay_scene

BODY_ROI = (560, 500, 1000, 190)  # 卡片說明文字（live 2026-12-02，1920 基準）
CARD_FIRST_X = 830.0
CARD_STEP_X = 310.0
CARD_Y = 430.0
CONFIRM = (1208.0, 793.0)
MAX_CONFIRM_ATTEMPTS = 3
MAX_SETTLE_WAITS = 8


def classify_text(text: str) -> str:
    t = "".join(text.lower().split())
    if "resource" in t:
        return "ego_resource"
    if "gift" in t:
        return "ego_gift"
    if "cost" in t:
        return "cost"
    return "other"


def pick_card(lines: list, preference: list[str]) -> tuple[int, str]:
    """lines：OCR 行（.text .box）。依卡片欄位分組、分類，回傳 (卡片索引 0 起, 理由)。"""
    cards: dict[int, list[str]] = {}
    for l in lines:
        cx = l.box[0] + l.box[2] / 2
        idx = max(0, round((cx - CARD_FIRST_X) / CARD_STEP_X))
        cards.setdefault(idx, []).append(l.text)
    if not cards:
        return 0, "fallback:no_card_text_read"
    kinds = {i: classify_text(" ".join(t)) for i, t in cards.items()}
    rank = {k: n for n, k in enumerate(preference)}
    best = min(sorted(kinds), key=lambda i: rank.get(kinds[i], len(rank)))
    return best, f"kinds={kinds} pref={preference}"


class RewardCardWorkflow:
    def __init__(self, settings: Settings | None = None) -> None:
        self._pref = list((settings or Settings()).reward_card_preference)
        self.notes: list[str] = []
        self.on_resume()

    def on_resume(self) -> None:
        self._card_clicked = False
        self._seen: list[str] | None = None
        self._waits = 0
        self._confirms = 0

    def step(self, view: View):
        if view.scene != "reward_card":
            return Stop(TerminationReason.UNKNOWN, f"reward_card_unexpected_scene:{view.scene}")
        if not self._card_clicked:
            lines = view.ocr(BODY_ROI, 0.3)
            texts = sorted(l.text for l in lines)
            if self._waits < MAX_SETTLE_WAITS and (not lines or texts != self._seen):
                self._seen = texts  # 卡片扇形展開／淡入動畫中：連續兩次讀到相同文字才決定
                self._waits += 1
                return Wait("reward_card_settling", 0.8)
            self._card_clicked = True
            idx, why = pick_card(lines, self._pref)
            self.notes.append(f"reward_card: pick {idx + 1} ({why})")
            return click_point((CARD_FIRST_X + CARD_STEP_X * idx, CARD_Y), f"reward_card:pick_card_{idx + 1} ({why})",
                               stay_scene("reward_card", timeout=2.0, description="card_clicked"),
                               retryable=False)
        if self._confirms >= MAX_CONFIRM_ATTEMPTS:
            return Stop(TerminationReason.UNKNOWN, "reward_card_confirm_not_accepted")
        self._confirms += 1
        return click_point(CONFIRM, "reward_card:confirm",
                           left_scene("reward_card", timeout=8.0, description="reward_confirm->next"))
