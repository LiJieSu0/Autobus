"""「E.G.O Gift GET!」獲得飾品確認框：只點 Confirm（gift.get_confirm）。其他 gift_get 變體尚未實作。"""
from __future__ import annotations

from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_anchor, left_scene, not_implemented


class GiftGetWorkflow:
    def on_resume(self) -> None:
        pass

    def step(self, view: View):
        act = click_anchor(view, "gift.get_confirm", "gift_get:confirm",
                           left_scene("gift_get", "init_gift", description="gift_get_confirm->next"))
        return act or not_implemented("gift_get")
