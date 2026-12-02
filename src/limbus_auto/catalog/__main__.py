"""CLI：python -m limbus_auto.catalog sync [--no-icons] | diff"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .diffing import formatDiff
from .sync import diffOnly, sync


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="limbus_auto.catalog")
    ap.add_argument("--out", type=Path, default=None, help="輸出目錄（預設 resources/catalog）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_sync = sub.add_parser("sync", help="從 wiki 同步並寫出 JSON")
    p_sync.add_argument("--no-icons", action="store_true", help="不下載飾品圖示")
    sub.add_parser("diff", help="只比較，不寫檔")
    args = ap.parse_args(argv)

    if args.cmd == "sync":
        result = sync(args.out, icons=not args.no_icons)
    else:
        result = diffOnly(args.out)
    print(formatDiff(result["diff"]))
    meta = result["meta"]
    print(f"counts: {meta['counts']}  warnings: {len(meta['warnings'])}")
    for w in meta["warnings"][:20]:
        print("  warning:", w)
    if result.get("icons"):
        ic = result["icons"]
        print(f"icons: {ic['downloaded']} saved ({ic['files']} files), {len(ic['missing'])} missing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
