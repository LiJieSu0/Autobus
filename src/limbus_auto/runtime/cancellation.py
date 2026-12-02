import threading


class CancellationToken:
    """鎖存式停止旗標：一旦 cancel 就不會自行解除（需新建 token）。"""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._reason = ""

    def cancel(self, reason: str = "") -> None:
        if not self._event.is_set():
            self._reason = reason
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    @property
    def reason(self) -> str:
        return self._reason

    def wait(self, seconds: float) -> bool:
        """睡眠至多 seconds 秒；遇停止立即返回。回傳 True 表示已被停止。"""
        return self._event.wait(max(0.0, seconds))
