"""耗时预算核对：冒烟集总时长必须 ≤ 20 分钟（1200 秒）。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from evalkit.common import print_kv


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="耗时预算核对")
    ap.add_argument("--meta", default="artifacts/run-meta.json")
    ap.add_argument("--suite", default="smoke")
    ap.add_argument("--budget", type=int, default=1200)
    ap.add_argument("--out", default="artifacts/timing.txt")
    args = ap.parse_args(argv)
    meta = json.loads(Path(args.meta).read_text(encoding="utf-8"))
    elapsed = float(meta.get("elapsed_seconds", 0))
    ok = elapsed <= args.budget
    lines = [
        "timing-check",
        "suite=" + args.suite,
        "cases=" + str(meta.get("cases")),
        "eval_run_seconds=" + str(elapsed),
        "budget_seconds=" + str(args.budget),
        "verdict=" + ("within-budget" if ok else "over-budget"),
    ]
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print_kv(suite=args.suite, elapsed_seconds=elapsed, budget=args.budget, verdict=lines[-1].split("=")[1])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
