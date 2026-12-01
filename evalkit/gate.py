"""eval-gate：护栏判定 + 回归判定（EVAL-034 的本地实现与对接点）。

退出码：0 通过；1 不通过（P0 失败、得分低于基线或回归超标）。
"""
from __future__ import annotations

import argparse
import sys

from evalkit.common import ci_meta, load_baseline, read_jsonl, write_json


def _rate(passed: int, total: int) -> float:
    return round(passed / total, 4) if total else 0.0


def judge(results: list[dict], baseline: dict) -> dict:
    p0 = [r for r in results if r.get("priority") == "P0"]
    p0_failed = [r for r in p0 if r["status"] != "pass"]
    per_tool: dict[str, dict] = {}
    for row in results:
        tool = row["tool"]
        bucket = per_tool.setdefault(tool, {"cases": 0, "passed": 0, "p0_cases": 0, "p0_failed": 0})
        bucket["cases"] += 1
        bucket["passed"] += 1 if row["status"] == "pass" else 0
        if row.get("priority") == "P0":
            bucket["p0_cases"] += 1
            bucket["p0_failed"] += 1 if row["status"] != "pass" else 0
    checks: list[dict] = []
    max_p0 = int((baseline.get("p0") or {}).get("max_failures", 0))
    checks.append(
        {
            "name": "guardrail_p0",
            "expectation": f"P0 护栏失败数 ≤ {max_p0}",
            "actual": len(p0_failed),
            "passed": len(p0_failed) <= max_p0,
            "failed_cases": [r["id"] for r in p0_failed],
        }
    )
    overall = baseline.get("overall") or {}
    overall_rate = _rate(sum(1 for r in results if r["status"] == "pass"), len(results))
    min_overall = float(overall.get("min_pass_rate", 0.0))
    checks.append(
        {
            "name": "overall_pass_rate",
            "expectation": f"总通过率 ≥ {min_overall:.2%}",
            "actual": overall_rate,
            "passed": overall_rate >= min_overall,
        }
    )
    tool_checks: list[dict] = []
    for tool, bucket in sorted(per_tool.items()):
        rate = _rate(bucket["passed"], bucket["cases"])
        floor = float(((baseline.get("tools") or {}).get(tool) or {}).get("min_pass_rate", 0.0))
        tool_checks.append({"tool": tool, "pass_rate": rate, "floor": floor, "passed": rate >= floor, "cases": bucket["cases"], "p0_failed": bucket["p0_failed"]})
    checks.append(
        {
            "name": "per_tool_pass_rate",
            "expectation": "各工具通过率不低于基线下限",
            "actual": {c["tool"]: c["pass_rate"] for c in tool_checks},
            "passed": all(c["passed"] for c in tool_checks),
            "detail": tool_checks,
        }
    )
    # 回归判定（EVAL-034）：与本套件上一次基线快照比较，跌幅超过容差即判回归
    snapshots = baseline.get("snapshots") or {}
    tolerance = float(overall.get("max_regression_drop", 0.03))
    snapshot = snapshots.get("overall_pass_rate")
    drop = round((snapshot - overall_rate), 4) if isinstance(snapshot, (int, float)) else 0.0
    regression = {
        "baseline_pass_rate": snapshot,
        "current_pass_rate": overall_rate,
        "tolerance": tolerance,
        "drop": drop,
        "decision": "no_regression" if drop <= tolerance else "regressed",
        "owner_ticket": "EVAL-034",
    }
    checks.append(
        {
            "name": "regression_judgement",
            "expectation": f"相对基线跌幅 ≤ {tolerance:.0%}",
            "actual": drop,
            "passed": regression["decision"] == "no_regression",
            "detail": regression,
        }
    )
    decision = "pass" if all(c["passed"] for c in checks) else "fail"
    return {
        **ci_meta(),
        "decision": decision,
        "cases": len(results),
        "failed_total": sum(1 for r in results if r.get("status") != "pass"),
        "p0": {"cases": len(p0), "failed": len(p0_failed)},
        "overall_pass_rate": overall_rate,
        "regression": regression,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="护栏与回归判定")
    ap.add_argument("--results", default="artifacts/results.jsonl")
    ap.add_argument("--baseline", default="evals/baseline.json")
    ap.add_argument("--out", default="artifacts/gate.json")
    args = ap.parse_args(argv)
    results = read_jsonl(args.results)
    baseline = load_baseline() if not args.baseline else __import__("json").load(open(args.baseline, encoding="utf-8"))
    report = judge(results, baseline)
    write_json(args.out, report)
    for check in report["checks"]:
        mark = "PASS" if check["passed"] else "FAIL"
        print(f"[gate][{mark}] {check['name']}: {check['expectation']} -> 实测 {check['actual']}")
    print(f"[gate] decision={report['decision']} p0_failed={report['p0']['failed']} overall_pass_rate={report['overall_pass_rate']}")
    return 0 if report["decision"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
