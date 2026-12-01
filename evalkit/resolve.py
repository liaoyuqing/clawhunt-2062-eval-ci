"""按触发事件决定本次跑哪个套件。

PR（改动 prompts/、AI 服务代码或 evals/）-> smoke
日程（每天 02:00 夜间）-> full
手动触发 -> workflow_dispatch 输入 suite（可选 tools 过滤）
"""
from __future__ import annotations

import argparse

from evalkit.common import gh_output, load_suite_config, print_kv

VALID_SUITES = ("smoke", "full", "guardrails")


def resolve(event: str, suite_input: str, tools_input: str, action: str) -> dict:
    cfg = load_suite_config()
    if event == "pull_request":
        suite = "smoke"
        reason = "PR 触发：跑冒烟集（固定种子每工具 10 条 + 全部 P0 护栏）"
    elif event == "schedule":
        suite = "full"
        reason = "夜间日程触发：跑全量回归"
    elif event == "workflow_dispatch":
        suite = (suite_input or "smoke").strip()
        reason = f"手动触发：指定套件 {suite}"
    else:
        suite = (suite_input or "smoke").strip()
        reason = f"其他事件 {event}：按输入 {suite} 执行"
    if suite not in VALID_SUITES:
        raise SystemExit(f"未知套件 {suite!r}，可选：{', '.join(VALID_SUITES)}")
    tools = [t.strip() for t in (tools_input or "").split(",") if t.strip()]
    limits = (cfg.get("suites") or {}).get(suite, {})
    return {
        "suite": suite,
        "reason": reason,
        "tools": ",".join(tools),
        "budget_seconds": int(limits.get("budget_seconds", 1200)),
        "event": event,
        "action": action or "",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="决定本次评测套件")
    ap.add_argument("--event", default="local")
    ap.add_argument("--suite", default="smoke")
    ap.add_argument("--tools", default="")
    ap.add_argument("--action", default="")
    ap.add_argument("--out", default="", help="额外写一份 JSON 供文档引用")
    args = ap.parse_args(argv)
    result = resolve(args.event, args.suite, args.tools, args.action)
    print_kv(**result)
    if args.out:
        from evalkit.common import write_json

        write_json(args.out, result)
    gh_output(**result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
