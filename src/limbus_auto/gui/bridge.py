"""pywebview 的 js_api：純 Python、不碰視窗／螢幕，可用假 session 單元測試。

session_factory(runs, dry_run, log) -> 具備 start()/stop()/resume()/status()/trace 的物件（MirrorSession）。
所有方法回傳可 JSON 序列化的 dict／list；失敗回 {"ok": False, "error": 訊息}，不丟例外給前端。"""
from __future__ import annotations

import base64
import json
import threading
import time
from dataclasses import asdict
from pathlib import Path

from limbus_auto.config import schema

LOG_LIMIT = 2000
_ERROR_WORDS = ("crashed", "not found", "unsupported", "failed to start", "could not", "capture_failed")


def _level(text: str) -> str:
    low = text.lower()
    if any(w in low for w in _ERROR_WORDS):
        return "ERROR"
    if low.startswith(("note:", "pending")) or "unknown" in low or "postcondition_failed" in low:
        return "WARN"
    return "INFO"


def _jsonable(obj):
    return json.loads(json.dumps(obj, ensure_ascii=False, default=str))


class Bridge:
    def __init__(self, session_factory, profile_path: Path | str, traces_root: Path | str = "traces") -> None:
        self._factory = session_factory
        self._profile = Path(profile_path)
        self._traces = Path(traces_root)
        self._session = None
        self._lock = threading.Lock()
        self._log: list[dict] = []
        self._log_base = 0  # 已被丟掉的筆數，讓 since 游標保持單調

    # ---------------- log ----------------
    def _append_log(self, text: str) -> None:
        for line in str(text).splitlines() or [""]:
            with self._lock:
                self._log.append({"t": time.strftime("%H:%M:%S"), "level": _level(line), "text": line})
                if len(self._log) > LOG_LIMIT:
                    drop = len(self._log) - LOG_LIMIT
                    del self._log[:drop]
                    self._log_base += drop

    def get_log(self, since: int = 0) -> dict:
        """since = 上次回傳的 next；回傳其後的新行與新的 next。"""
        with self._lock:
            start = max(0, int(since) - self._log_base)
            return {"next": self._log_base + len(self._log), "lines": list(self._log[start:])}

    # ---------------- 執行控制 ----------------
    def get_status(self) -> dict:
        s = self._session
        if s is None:
            return {"state": "idle", "running": False, "paused": False, "run_index": 0, "run_total": 0,
                    "last_result": None, "pause_reason": "", "dry_run": False}
        st = dict(s.status())
        st["state"] = "paused" if st.get("paused") else "running" if st.get("running") else "idle"
        return _jsonable(st)

    def start(self, runs: int | None = None, dry_run: bool = False) -> dict:
        s = self._session
        if s is not None and s.status().get("running"):
            return {"ok": False, "error": "已在執行中"}
        try:
            if runs is not None:
                runs = int(runs)
                if runs < 1:
                    return {"ok": False, "error": "輪數必須 >= 1"}
            self._session = s = self._factory(runs, bool(dry_run), self._append_log)
            self._append_log(f"start: runs={runs if runs is not None else 'profile'} dry_run={bool(dry_run)}")
            if not s.start():
                return {"ok": False, "error": "已在執行中"}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        return {"ok": True}

    def stop(self) -> dict:
        if self._session is None:
            return {"ok": False, "error": "尚未開始"}
        self._session.stop()
        self._append_log("stop requested (GUI)")
        return {"ok": True}

    def resume(self) -> dict:
        s = self._session
        if s is None or not s.status().get("paused"):
            return {"ok": False, "error": "目前沒有暫停"}
        s.resume()
        self._append_log("resume (GUI)")
        return {"ok": True}

    # ---------------- 設定 ----------------
    def get_settings(self) -> dict:
        try:
            return {"ok": True, "settings": _jsonable(asdict(schema.load(self._profile)))}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    def save_settings(self, patch: dict) -> dict:
        """patch 合併進目前的 profile（未給的欄位保持原值），通過 schema 驗證才寫檔。"""
        try:
            cur = asdict(schema.load(self._profile))
            if not isinstance(patch, dict):
                return {"ok": False, "error": "設定必須是物件"}
            data = {**cur, **patch}
            err = _type_errors(cur, data)
            if err:
                return {"ok": False, "error": err}
            new = schema.from_dict(data)
            schema.save(new, self._profile)
            return {"ok": True, "settings": _jsonable(asdict(new))}
        except (schema.ConfigError, TypeError, ValueError) as e:
            return {"ok": False, "error": str(e)}
        except OSError as e:
            return {"ok": False, "error": f"寫檔失敗: {e}"}

    # ---------------- 畫面／決策 ----------------
    def _trace_dir(self) -> Path | None:
        tr = getattr(self._session, "trace", None)
        if tr is not None:
            return Path(tr.dir)
        if self._traces.is_dir():
            runs = [d for d in self._traces.iterdir() if d.is_dir()]
            return max(runs, key=lambda d: d.stat().st_mtime) if runs else None
        return None

    def latest_keyframe(self, known: str = "") -> dict:
        """目前 trace 最新一張關鍵幀（960x540 jpg）。known = 前端已顯示的檔名，相同就不重送圖。"""
        d = self._trace_dir()
        frames = sorted((d / "keyframes").glob("*.jpg")) if d is not None and (d / "keyframes").is_dir() else []
        if not frames:
            return {"ok": False, "error": "尚無關鍵幀"}
        last = frames[-1]
        label = last.stem.split("_", 1)[1] if "_" in last.stem else last.stem
        if last.name == known:
            return {"ok": True, "name": last.name, "label": label, "unchanged": True}
        try:
            b64 = base64.b64encode(last.read_bytes()).decode("ascii")
        except OSError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "name": last.name, "label": label, "path": str(last),
                "data_url": f"data:image/jpeg;base64,{b64}"}

    def recent_decisions(self, n: int = 5) -> list[dict]:
        tr = getattr(self._session, "trace", None)
        if tr is None:
            return []
        evs = [e for e in tr.events if e.get("kind") in ("decision", "act")]
        return _jsonable(evs[-max(1, int(n)):])


def _type_errors(cur: dict, data: dict) -> str:
    for k, v in data.items():
        ref = cur.get(k)
        if ref is None:
            continue
        if isinstance(ref, bool):
            ok = isinstance(v, bool)
        elif isinstance(ref, int):
            ok = isinstance(v, int) and not isinstance(v, bool)
        elif isinstance(ref, float):
            ok = isinstance(v, (int, float)) and not isinstance(v, bool)
        else:
            ok = isinstance(v, type(ref))
        if not ok:
            return f"{k} 型別錯誤: 需要 {type(ref).__name__}，收到 {type(v).__name__}"
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in data["act_delay"]):
        return "act_delay 必須是數字"
    if not all(isinstance(x, int) and not isinstance(x, bool) for x in data["keyword_weights"].values()):
        return "keyword_weights 的權重必須是整數"
    return ""
