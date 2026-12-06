"""pywebview 的 js_api：純 Python、不碰視窗／螢幕，可用假 session 單元測試。

session_factory(runs, dry_run, log) -> 具備 start()/stop()/resume()/status()/trace 的物件（MirrorSession）。
所有方法回傳可 JSON 序列化的 dict／list；失敗回 {"ok": False, "error": 訊息}，不丟例外給前端。"""
from __future__ import annotations

import base64
import json
import re
import threading
import time
from dataclasses import asdict
from pathlib import Path

from limbus_auto.config import schema

LOG_LIMIT = 2000
MAX_KEYFRAMES = 60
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


def _gift_row(g: dict) -> dict:
    r = {"id": g.get("id", ""), "name": g.get("name", ""), "keyword": g.get("keyword") or "", "tier": g.get("tier") or "",
         "sin": g.get("sin") or "", "cost": g.get("cost"), "upgrade_level": g.get("upgrade_level"),
         "section": g.get("section") or "", "desc": g.get("desc") or ""}
    r["_hay"] = " ".join(str(r[k]) for k in ("id", "name", "keyword", "tier", "sin", "section", "desc")).lower()
    return r


def _event_row(e: dict) -> dict:
    opts = [{"text": str(o.get("text", "")), "desc": str(o.get("desc") or "")} for o in e.get("options") or [] if isinstance(o, dict)]
    r = {"id": e.get("id", ""), "name": e.get("name", ""), "location": e.get("location") or "", "options": opts}
    r["_hay"] = " ".join([r["id"], r["name"], r["location"]] + [o["text"] for o in opts]).lower()
    return r


def _theme_row(t: dict) -> dict:
    r = {"id": t.get("id", ""), "name": t.get("name", ""), "floors": t.get("floors") or [], "bosses": t.get("bosses") or [],
         "gift_names": t.get("gift_names") or []}
    r["_hay"] = " ".join([r["id"], r["name"]] + [str(x) for x in r["bosses"] + r["gift_names"]]).lower()
    return r


_BROWSE_KINDS = {"gifts": _gift_row, "events": _event_row, "themes": _theme_row}


class Bridge:
    def __init__(self, session_factory, profile_path: Path | str, traces_root: Path | str = "traces",
                 window_factory=None, notifier_factory=None, catalog_dir: Path | str | None = None,
                 catalog_sync=None) -> None:
        self._factory = session_factory
        self._catalog_dir = Path(catalog_dir) if catalog_dir is not None else None
        self._catalog_sync = catalog_sync  # (out_dir, log) -> {'diff','meta',...}（測試可注入，不連網）
        self._catalog_job: dict = {"state": "idle", "text": ""}
        self._window_factory = window_factory      # () -> GameWindow（測試可注入）
        self._notifier_factory = notifier_factory  # (toast, sound) -> notifier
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

    def shutdown(self) -> None:
        """視窗關閉時呼叫：停止 session 並等背景執行緒收尾，避免殘留 hook/輸入執行緒。"""
        s = self._session
        if s is None:
            return
        try:
            s.stop()
            s.join(timeout=5)
        except Exception:
            pass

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

    def _hits_for(self, d: Path | None, name: str) -> list[dict]:
        """關鍵幀對應的辨識框：優先 keyframe 欄位相符的 observe 事件，否則取序號不晚於該幀的最近一筆。"""
        try:
            tr = getattr(self._session, "trace", None)
            evs = list(tr.events) if tr is not None else (self._events(d) if d is not None else [])
            obs = [e for e in evs if e.get("kind") == "observe"]
            hit = next((e for e in obs if e.get("keyframe") == name), None)
            if hit is None:
                m = re.match(r"(\d+)_", name)
                if m:
                    prior = [e for e in obs if isinstance(e.get("seq"), int) and e["seq"] <= int(m[1])]
                    hit = prior[-1] if prior else None
            return _jsonable([h for h in ((hit or {}).get("hits") or []) if isinstance(h, dict)])
        except Exception:  # noqa: BLE001
            return []

    def latest_keyframe(self, known: str = "") -> dict:
        """目前 trace 最新一張關鍵幀（960x540 jpg）。known = 前端已顯示的檔名，相同就不重送圖。"""
        d = self._trace_dir()
        frames = sorted((d / "keyframes").glob("*.jpg")) if d is not None and (d / "keyframes").is_dir() else []
        if not frames:
            return {"ok": False, "error": "尚無關鍵幀"}
        last = frames[-1]
        label = last.stem.split("_", 1)[1] if "_" in last.stem else last.stem
        if last.name == known:
            return {"ok": True, "name": last.name, "label": label, "unchanged": True,
                    "hits": self._hits_for(d, last.name), "base_size": [1920, 1080]}
        try:
            b64 = base64.b64encode(last.read_bytes()).decode("ascii")
        except OSError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "name": last.name, "label": label, "path": str(last),
                "data_url": f"data:image/jpeg;base64,{b64}",
                "hits": self._hits_for(d, last.name), "base_size": [1920, 1080]}

    def recent_decisions(self, n: int = 5) -> list[dict]:
        tr = getattr(self._session, "trace", None)
        if tr is None:
            return []
        evs = [e for e in tr.events if e.get("kind") in ("decision", "act")]
        return _jsonable(evs[-max(1, int(n)):])

    # ---------------- 紀錄與證據 ----------------
    def _run_dir(self, run_id: str) -> Path | None:
        """只接受 traces 根目錄下實際存在的 run_* 子目錄名（擋 .. 與路徑分隔）。"""
        if not isinstance(run_id, str) or not run_id.startswith("run_") or run_id != Path(run_id).name:
            return None
        d = self._traces / run_id
        return d if d.is_dir() else None

    @staticmethod
    def _events(d: Path) -> list[dict]:
        out: list[dict] = []
        for f in sorted(d.glob("dump_*/events.jsonl")):
            try:
                for line in f.read_text(encoding="utf-8").splitlines():
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
            except OSError:
                pass
        return out

    @staticmethod
    def _frames(d: Path) -> list[str]:
        kd = d / "keyframes"
        return sorted(p.name for p in kd.glob("*.jpg")) if kd.is_dir() else []

    def list_runs(self, limit: int = 30) -> list[dict]:
        if not self._traces.is_dir():
            return []
        dirs = sorted((x for x in self._traces.iterdir() if x.is_dir() and x.name.startswith("run_")),
                      key=lambda x: x.name, reverse=True)[:max(1, int(limit))]
        out = []
        for d in dirs:
            stop = next((e for e in reversed(self._events(d)) if e.get("kind") == "stop"), None)
            m = re.match(r"run_(\d{8})_(\d{6})", d.name)
            start = (f"{m[1][:4]}-{m[1][4:6]}-{m[1][6:]} {m[2][:2]}:{m[2][2:4]}:{m[2][4:]}" if m else "")
            out.append({"id": d.name, "start": start,
                        "reason": stop.get("reason", "") if stop else "進行中／未結束",
                        "detail": stop.get("detail", "") if stop else "",
                        "finished": stop is not None, "keyframes": len(self._frames(d))})
        return out

    def run_detail(self, run_id: str) -> dict:
        d = self._run_dir(run_id)
        if d is None:
            return {"ok": False, "error": "找不到該次執行"}
        decisions = [{"scene": e.get("scene", ""), "step": e.get("step", ""), "reason": e.get("reason", "")}
                     for e in self._events(d) if e.get("kind") == "decision"]
        frames = self._frames(d)
        return {"ok": True, "id": run_id, "decisions": decisions[-200:],
                "total_keyframes": len(frames), "keyframes": frames[-MAX_KEYFRAMES:]}

    def keyframe_image(self, run_id: str, name: str) -> dict:
        d = self._run_dir(run_id)
        if d is None or not isinstance(name, str) or name not in self._frames(d):
            return {"ok": False, "error": "找不到關鍵幀"}
        try:
            b64 = base64.b64encode((d / "keyframes" / name).read_bytes()).decode("ascii")
        except OSError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "name": name, "data_url": f"data:image/jpeg;base64,{b64}"}

    # ---------------- 資料（wiki） ----------------
    def _cat_dir(self) -> Path:
        if self._catalog_dir is None:
            from limbus_auto.catalog.sync import defaultCatalogDir
            self._catalog_dir = defaultCatalogDir()
        return self._catalog_dir

    def catalog_status(self) -> dict:
        """目前 resources/catalog 的版本（抓取時間、筆數、警告數）與更新工作狀態。"""
        try:
            meta = json.loads((self._cat_dir() / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        return {"fetched_at": meta.get("fetched_at", ""), "counts": meta.get("counts", {}),
                "warnings": len(meta.get("warnings", [])), "job": dict(self._catalog_job)}

    def catalog_browse(self, kind: str, query: str = "", offset: int = 0, limit: int = 50) -> dict:
        """分頁瀏覽 catalog（gifts／events／themes）。query 比對名稱、關鍵字等文字欄位（不分大小寫）。只讀 json，不碰圖示。"""
        if kind not in _BROWSE_KINDS:
            return {"ok": False, "error": f"不支援的資料類型: {kind!r}"}
        try:
            offset, limit = int(offset), int(limit)
        except (TypeError, ValueError):
            return {"ok": False, "error": "offset／limit 必須是整數"}
        if offset < 0 or limit < 1:
            return {"ok": False, "error": "offset 必須 >= 0、limit 必須 >= 1"}
        limit = min(limit, 200)
        if not isinstance(query, str):
            return {"ok": False, "error": "query 必須是字串"}
        try:
            data = json.loads((self._cat_dir() / f"{kind}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            return {"ok": False, "error": f"讀不到 {kind}.json（請先到資料頁更新）: {type(e).__name__}"}
        if not isinstance(data, list):
            return {"ok": False, "error": f"{kind}.json 格式不符"}
        q = query.strip().lower()
        rows = [_BROWSE_KINDS[kind](x) for x in data if isinstance(x, dict)]
        if q:
            rows = [r for r in rows if q in r["_hay"]]
        total = len(rows)
        page = [{k: v for k, v in r.items() if k != "_hay"} for r in rows[offset:offset + limit]]
        return {"ok": True, "kind": kind, "total": total, "offset": offset, "rows": page}

    def catalog_events(self) -> dict:
        """事件下拉用：id、名稱、選項文字（event_overrides 編輯器用）。"""
        try:
            data = json.loads((self._cat_dir() / "events.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            return {"ok": False, "error": f"讀不到 events.json: {type(e).__name__}"}
        return {"ok": True, "events": [
            {"id": e.get("id", ""), "name": e.get("name", ""), "options": [str(o.get("text", "")) for o in e.get("options") or []]}
            for e in data if isinstance(e, dict) and e.get("id")]}

    def update_catalog(self) -> dict:
        """背景執行 wiki 同步（會寫 resources/catalog）。執行鏡牢時不允許，避免換掉正在用的資料。"""
        if self._session is not None and self._session.status().get("running"):
            return {"ok": False, "error": "鏡牢執行中，請先停止再更新資料"}
        with self._lock:
            if self._catalog_job["state"] == "running":
                return {"ok": False, "error": "已在更新中"}
            self._catalog_job = {"state": "running", "text": ""}

        def work() -> None:
            try:
                from limbus_auto.catalog.diffing import formatDiff

                fn = self._catalog_sync
                if fn is None:
                    from limbus_auto.catalog.sync import sync
                    fn = lambda out, log: sync(out, icons=True, log=log)  # noqa: E731
                result = fn(self._cat_dir(), self._append_log)
                text = formatDiff(result["diff"])
                self._append_log("wiki 資料更新完成")
                self._append_log(text)
                self._catalog_job = {"state": "done", "text": text}
            except Exception as e:  # noqa: BLE001  網路／解析錯誤都回報給畫面
                self._append_log(f"wiki 資料更新失敗: {type(e).__name__}: {e}")
                self._catalog_job = {"state": "error", "text": f"{type(e).__name__}: {e}"}

        threading.Thread(target=work, name="catalog-sync", daemon=True).start()
        return {"ok": True}

    # ---------------- 系統 ----------------
    def detect_window(self) -> dict:
        """只做 Win32 查詢（找視窗、讀 client 尺寸），不截圖、不切前景。"""
        try:
            if self._window_factory is not None:
                w = self._window_factory()
            else:
                from limbus_auto.platform.windows.window import GameWindow
                w = GameWindow()
            if not w.find():
                return {"ok": True, "found": False, "supported": False, "issues": ["no_window"], "width": 0, "height": 0}
            r = w.check_supported()
            return {"ok": True, "found": True, "supported": bool(r.ok), "issues": list(r.issues),
                    "width": r.width, "height": r.height}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    def test_toast(self) -> dict:
        try:
            cfg = schema.load(self._profile)
            if self._notifier_factory is not None:
                n = self._notifier_factory(cfg.notify_toast, cfg.notify_sound)
            else:
                from limbus_auto.notify import ToastNotifier
                n = ToastNotifier(toast=cfg.notify_toast, sound=cfg.notify_sound)
            n.notify("limbus-auto 測試通知", "看到這則訊息代表通知設定正常")
            return {"ok": True, "toast": cfg.notify_toast, "sound": cfg.notify_sound}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}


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
    if data.get("shop_keyword_refresh_min_cost", 0) < 0:
        return "shop_keyword_refresh_min_cost 必須 >= 0"
    picks = data.get("starlight_picks", [])
    if not isinstance(picks, list) or not all(isinstance(x, int) and not isinstance(x, bool) for x in picks):
        return "starlight_picks 必須是整數清單"
    ov = data.get("event_overrides", {})
    if not isinstance(ov, dict) or not all(isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip() for k, v in ov.items()):
        return "event_overrides 必須是「事件 → 選項」的非空字串對照"
    return ""
