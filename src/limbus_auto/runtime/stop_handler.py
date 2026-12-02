from typing import Callable

from limbus_auto.runtime.cancellation import CancellationToken
from limbus_auto.runtime.ports import InputPort


def make_stop_handler(
    cancel: CancellationToken,
    input_port: InputPort,
    reason: str = "user_stopped",
    after: Callable[[], None] | None = None,
) -> Callable[[], None]:
    """停止順序：先鎖存閘門，再 halt 輸入（鎖存＋釋放持有鍵），最後才做其他事（存證據、通知）。"""

    def handler() -> None:
        cancel.cancel(reason)
        input_port.halt()
        if after is not None:
            after()

    return handler
