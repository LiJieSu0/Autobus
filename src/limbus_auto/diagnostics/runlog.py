from __future__ import annotations

import threading
import time
import traceback
from pathlib import Path
from typing import Any


class RunLog:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._fp = None

    def open(self) -> "RunLog":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fp = open(self.path, "a", encoding="utf-8")
        return self

    def close(self) -> None:
        with self._lock:
            fp = self._fp
            self._fp = None
        if fp is not None:
            try:
                fp.flush()
                fp.close()
            except OSError:
                pass

    def write(self, level: str, msg: str, **fields: Any) -> None:
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        thread = threading.current_thread().name
        parts = [f"{ts} [{level}] [{thread}] {msg}"]
        for k, v in fields.items():
            try:
                parts.append(f" {k}={v!r}")
            except Exception:
                parts.append(f" {k}=<unrepr>")
        line = "".join(parts) + "\n"
        with self._lock:
            fp = self._fp
            if fp is None:
                return
            try:
                fp.write(line)
                fp.flush()
            except OSError:
                pass

    def info(self, msg: str, **fields: Any) -> None:
        self.write("INFO", msg, **fields)

    def warn(self, msg: str, **fields: Any) -> None:
        self.write("WARN", msg, **fields)

    def error(self, msg: str, **fields: Any) -> None:
        self.write("ERROR", msg, **fields)

    def exception(self, msg: str, **fields: Any) -> None:
        fields.setdefault("traceback", traceback.format_exc())
        self.write("ERROR", msg, **fields)
