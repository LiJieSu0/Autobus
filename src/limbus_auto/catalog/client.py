"""MediaWiki API 用戶端：明確 User-Agent、請求間隔、重試與逾時。"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

API_URL = "https://limbuscompany.wiki.gg/api.php"
USER_AGENT = "limbus-auto/0.1 (personal use)"
MIN_INTERVAL_SEC = 0.5


class WikiError(RuntimeError):
    pass


class WikiClient:
    def __init__(self, api_url: str = API_URL, interval: float = MIN_INTERVAL_SEC,
                 timeout: float = 30.0, retries: int = 3):
        self.api_url = api_url
        self.interval = max(interval, MIN_INTERVAL_SEC)
        self.timeout = timeout
        self.retries = retries
        self._last = 0.0

    def _throttle(self) -> None:
        wait = self.interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()

    def get_bytes(self, url: str) -> bytes:
        last_err: Exception | None = None
        for attempt in range(self.retries):
            self._throttle()
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return resp.read()
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last_err = e
                time.sleep(2 ** attempt)
        raise WikiError(f"GET failed after {self.retries} tries: {url}: {last_err}")

    def api(self, **params) -> dict:
        params.setdefault("format", "json")
        params.setdefault("formatversion", "2")
        url = self.api_url + "?" + urllib.parse.urlencode(params)
        data = json.loads(self.get_bytes(url).decode("utf-8"))
        if "error" in data:
            raise WikiError(f"API error {data['error']}: {url}")
        return data

    def page_content(self, title: str) -> tuple[str, int]:
        """回傳 (wikitext, revision id)。"""
        data = self.api(action="query", prop="revisions", rvprop="content|ids",
                        rvslots="main", titles=title)
        page = data["query"]["pages"][0]
        if page.get("missing"):
            raise WikiError(f"page missing: {title}")
        rev = page["revisions"][0]
        return rev["slots"]["main"]["content"], rev["revid"]

    def search_pages(self, query: str) -> list[str]:
        titles: list[str] = []
        offset = 0
        while True:
            data = self.api(action="query", list="search", srsearch=query,
                            srlimit=500, sroffset=offset, srnamespace=0)
            titles += [h["title"] for h in data["query"]["search"]]
            if "continue" not in data:
                return titles
            offset = data["continue"]["sroffset"]

    def image_urls(self, filenames: list[str]) -> dict[str, str]:
        """檔名（不含 File:）→ 實際 URL；缺檔者不在結果中。"""
        out: dict[str, str] = {}
        for i in range(0, len(filenames), 40):
            chunk = filenames[i:i + 40]
            data = self.api(action="query", prop="imageinfo", iiprop="url",
                            titles="|".join("File:" + f for f in chunk))
            back = {}
            for n in data["query"].get("normalized", []):
                back[n["to"]] = n["from"]
            for p in data["query"]["pages"]:
                if p.get("missing") or not p.get("imageinfo"):
                    continue
                title = p["title"]
                orig = back.get(title, title)
                out[orig.removeprefix("File:")] = p["imageinfo"][0]["url"]
        return out
