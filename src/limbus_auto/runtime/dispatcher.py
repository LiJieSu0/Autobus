from __future__ import annotations

import queue
import threading
import time
from typing import Callable

from limbus_auto.runtime.ports import Guard, LowLevelInput

MOUSE_LEFT = "mouse_left"
DRAG_STEPS = 20


class InputStopped(Exception):
    """停止閘門已鎖存：不再送出任何 move／down。"""


class _Command:
    def __init__(self, fn: Callable[[], None]) -> None:
        self.fn = fn
        self.done = threading.Event()
        self.error: BaseException | None = None


class InputDispatcher:
    """單一輸入派送執行緒。所有輸入由 worker 依序送出；停止狀態與送出共用同一把鎖，
    因此 halt() 返回後不會再有新的 move／down。停止後只允許 up。
    持有狀態在 up 成功後才移除；釋放失敗會保留，供後續 release_all 重試。"""

    def __init__(self, low: LowLevelInput) -> None:
        self._low = low
        self._lock = threading.Lock()
        self._stopped = False
        self._held: set[str] = set()
        self._queue: queue.Queue[_Command | None] = queue.Queue()
        self._closed = False
        self._worker = threading.Thread(target=self._run, name="input-dispatcher", daemon=True)
        self._worker.start()

    # ---- 公開 API（InputPort） ----
    @property
    def held(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._held)

    @property
    def stopped(self) -> bool:
        with self._lock:
            return self._stopped

    def move(self, screen_pt, guard: Guard | None = None) -> None:
        self._submit(lambda: self._step(lambda: self._low.mouse_move(screen_pt), guard))

    def click(self, screen_pt, guard: Guard | None = None) -> None:
        self._submit(lambda: self._click(screen_pt, guard))

    def press_key(self, key: str, guard: Guard | None = None) -> None:
        self._submit(lambda: self._press(key, guard))

    def drag(self, start, end, duration: float, guard: Guard | None = None) -> None:
        self._submit(lambda: self._drag(start, end, duration, guard))

    def halt(self) -> tuple[str, ...]:
        """鎖存停止並釋放持有鍵。回傳仍未釋放成功者（理想為空）。"""
        with self._lock:
            self._stopped = True
            return self._release_locked()

    def release_all(self) -> tuple[str, ...]:
        with self._lock:
            return self._release_locked()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._queue.put(None)
        self._worker.join(timeout=2.0)

    # ---- 內部 ----
    def _submit(self, fn: Callable[[], None]) -> None:
        if self._closed:
            raise InputStopped("dispatcher closed")
        cmd = _Command(fn)
        self._queue.put(cmd)
        cmd.done.wait()
        if cmd.error is not None:
            raise cmd.error

    def _run(self) -> None:
        while True:
            cmd = self._queue.get()
            if cmd is None:
                return
            try:
                cmd.fn()
            except BaseException as e:  # noqa: BLE001 - 轉交給呼叫端
                cmd.error = e
            finally:
                cmd.done.set()

    def _step(self, send: Callable[[], None], guard: Guard | None = None, up: bool = False) -> None:
        """取得派送權（鎖）後才檢查停止與 guard，再送出。up 步驟在停止後仍允許。"""
        with self._lock:
            if self._stopped and not up:
                raise InputStopped("stopped")
            if guard is not None:
                guard()
            send()

    def _down(self, guard: Guard | None) -> None:
        """left-down：鎖內再檢查停止與 guard（move 之後視窗可能已換掉／失去前景）。"""
        with self._lock:
            if self._stopped:
                raise InputStopped("stopped")
            if guard is not None:
                guard()
            self._held.add(MOUSE_LEFT)  # 先登記：down 可能部分成功
            self._low.mouse_down()

    def _release_left(self) -> None:
        with self._lock:
            still_held = MOUSE_LEFT in self._held
        if still_held:
            self._up(MOUSE_LEFT, self._low.mouse_up)

    def _click(self, pt, guard: Guard | None) -> None:
        self._step(lambda: self._low.mouse_move(pt), guard)
        try:
            self._down(guard)
        finally:  # down 部分成功後拋例外也要放開（Codex 審查 #6）
            self._release_left()

    def _drag(self, start, end, duration: float, guard: Guard | None) -> None:
        """left-down 於起點 → 分段線性 move → left-up 於終點。每段都在鎖內檢查停止閘門；
        任何離開路徑（含停止、例外）都保證左鍵被放開。"""
        self._step(lambda: self._low.mouse_move(start), guard)
        try:
            self._down(guard)
            pause = max(0.0, duration) / DRAG_STEPS
            for i in range(1, DRAG_STEPS + 1):
                time.sleep(pause)  # 鎖外等待，halt() 隨時可介入
                pt = (round(start[0] + (end[0] - start[0]) * i / DRAG_STEPS),
                      round(start[1] + (end[1] - start[1]) * i / DRAG_STEPS))
                # 每段都核驗 guard：拖曳途中失去前景或視窗移動就中止（Codex 審查 #3）
                self._step(lambda: self._low.mouse_move(pt), guard)
        finally:
            self._release_left()

    def _press(self, key: str, guard: Guard | None) -> None:
        with self._lock:
            if self._stopped:
                raise InputStopped("stopped")
            if guard is not None:
                guard()
            self._held.add(key)
            try:
                self._low.key_down(key)
            except OSError:
                raise  # 可能部分成功：保留持有狀態供 release_all
            except Exception:
                self._held.discard(key)  # 例如不支援的鍵：確定沒送出
                raise
        self._up(key, lambda: self._low.key_up(key))

    def _up(self, name: str, send_up: Callable[[], None]) -> None:
        """送 up；失敗補送一次；仍失敗就保留持有狀態並拋出。"""
        with self._lock:
            try:
                send_up()
            except OSError:
                send_up()  # 再失敗就讓例外往外拋，_held 保留
            self._held.discard(name)

    def _release_locked(self) -> tuple[str, ...]:
        remaining: list[str] = []
        for name in sorted(self._held):
            try:
                if name == MOUSE_LEFT:
                    self._low.mouse_up()
                else:
                    self._low.key_up(name)
            except OSError:
                remaining.append(name)
                continue
            self._held.discard(name)
        return tuple(remaining)
