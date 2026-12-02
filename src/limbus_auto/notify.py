"""停止通知：Windows Toast＋提示音。非同步、失敗不影響停止。"""
from __future__ import annotations

import threading
from typing import Callable, Protocol


class Notifier(Protocol):
    def notify(self, title: str, message: str) -> None: ...


class ToastNotifier:
    def __init__(self, toast: bool = True, sound: bool = True, app_id: str = "limbus-auto") -> None:
        self._toast = toast
        self._sound = sound
        self._app_id = app_id

    def notify(self, title: str, message: str) -> None:
        if self._toast:
            from winotify import Notification, audio

            n = Notification(app_id=self._app_id, title=title, msg=message, duration="long")
            if self._sound:
                n.set_audio(audio.Default, loop=False)
            n.show()
        elif self._sound:
            import winsound

            winsound.MessageBeep(winsound.MB_ICONHAND)


def notify_async(
    notifier: Notifier | None,
    title: str,
    message: str,
    on_error: Callable[[BaseException], None] | None = None,
) -> threading.Thread | None:
    """背景執行緒送通知；任何例外都吞掉（回報給 on_error），絕不影響呼叫端。"""
    if notifier is None:
        return None

    def run() -> None:
        try:
            notifier.notify(title, message)
        except BaseException as e:  # noqa: BLE001
            if on_error is not None:
                try:
                    on_error(e)
                except Exception:  # noqa: BLE001
                    pass

    t = threading.Thread(target=run, name="notify", daemon=True)
    t.start()
    return t
