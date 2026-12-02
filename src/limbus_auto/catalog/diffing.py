"""與舊 JSON 比較，輸出新增／變更／刪除清單。"""
from __future__ import annotations


def diffRecords(old: list[dict], new: list[dict], key: str = "id") -> dict:
    old_map = {r[key]: r for r in old}
    new_map = {r[key]: r for r in new}
    added = sorted(k for k in new_map if k not in old_map)
    removed = sorted(k for k in old_map if k not in new_map)
    changed = []
    for k in sorted(set(old_map) & set(new_map)):
        fields = sorted(f for f in set(old_map[k]) | set(new_map[k])
                        if old_map[k].get(f) != new_map[k].get(f))
        if fields:
            changed.append({"id": k, "fields": fields})
    return {"added": added, "removed": removed, "changed": changed}


def formatDiff(report: dict[str, dict], limit: int = 30) -> str:
    lines = []
    for name, d in report.items():
        lines.append(f"[{name}] +{len(d['added'])} ~{len(d['changed'])} -{len(d['removed'])}")
        shown = 0
        for k in d["added"][:limit]:
            lines.append(f"  + {k}")
            shown += 1
        for c in d["changed"][:limit]:
            lines.append(f"  ~ {c['id']}: {', '.join(c['fields'])}")
            shown += 1
        for k in d["removed"][:limit]:
            lines.append(f"  - {k}")
            shown += 1
        total = len(d["added"]) + len(d["changed"]) + len(d["removed"])
        if total > shown:
            lines.append(f"  ... 另有 {total - shown} 筆未列出")
    return "\n".join(lines)
