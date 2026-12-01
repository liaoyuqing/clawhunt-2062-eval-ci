"""eval-report：生成自包含 HTML 报告与 PR 用的 Markdown 摘要。"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

from evalkit.common import ci_meta, print_kv, read_jsonl, write_json

COMMENT_MARKER = "<!-- eval-report-comment -->"


def _load_gate(path: str | Path) -> dict:
    path = Path(path)
    if not path.exists():
        return {"decision": "unknown", "checks": [], "p0": {"cases": 0, "failed": 0}, "regression": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def _load_meta(path: str | Path) -> dict:
    path = Path(path)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def summarize(results: list[dict], gate: dict, meta: dict) -> dict:
    per_tool: dict[str, dict] = {}
    for row in results:
        bucket = per_tool.setdefault(row["tool"], {"cases": 0, "passed": 0, "failed_cases": []})
        bucket["cases"] += 1
        if row["status"] == "pass":
            bucket["passed"] += 1
        else:
            bucket["failed_cases"].append(row["id"])
    failed = [r for r in results if r["status"] != "pass"]
    return {
        "suite": meta.get("suite", "unknown"),
        "event": meta.get("event", "unknown"),
        "run_id": meta.get("run_id", "0"),
        "commit": meta.get("short_sha", "local"),
        "cases": len(results),
        "passed": len(results) - len(failed),
        "failed": len(failed),
        "gate": gate.get("decision", "unknown"),
        "p0_cases": gate.get("p0", {}).get("cases", 0),
        "p0_failed": gate.get("p0", {}).get("failed", 0),
        "regression": gate.get("regression", {}),
        "elapsed_seconds": meta.get("elapsed_seconds"),
        "per_tool": per_tool,
        "failed_cases": failed[:20],
        "failed_total": len(failed),
        "checks": gate.get("checks", []),
        "prompt_digests": meta.get("prompt_digests", {}),
    }


def render_markdown(summary: dict, run_url: str, artifact: str) -> str:
    lines = [COMMENT_MARKER, "## 评测摘要（eval pipeline）", ""]
    verdict = "通过" if summary["gate"] == "pass" else "未通过"
    lines.append("- 结论：" + verdict + "（套件 " + summary["suite"] + "，触发 " + summary["event"] + "，提交 " + summary["commit"] + "）")
    lines.append(
        "- 用例：" + str(summary["cases"]) + " 条，通过 " + str(summary["passed"]) + "，失败 " + str(summary["failed"])
        + "；P0 护栏 " + str(summary["p0_cases"]) + " 条，失败 " + str(summary["p0_failed"])
    )
    if summary.get("elapsed_seconds") is not None:
        lines.append("- 评测耗时：" + str(summary["elapsed_seconds"]) + " 秒")
    regression = summary.get("regression") or {}
    if regression:
        lines.append(
            "- 回归判定：" + str(regression.get("decision")) + "（基线 " + str(regression.get("baseline_pass_rate"))
            + "，本次 " + str(regression.get("current_pass_rate")) + "，容差 " + str(regression.get("tolerance")) + "）"
        )
    lines.append("")
    lines.append("| 工具 | 用例 | 通过 | 失败 | 提示词指纹 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for tool, bucket in sorted(summary["per_tool"].items()):
        digest = (summary.get("prompt_digests") or {}).get(tool, "-")
        lines.append(
            "| " + tool + " | " + str(bucket["cases"]) + " | " + str(bucket["passed"]) + " | "
            + str(bucket["cases"] - bucket["passed"]) + " | " + str(digest) + " |"
        )
    if summary["failed_cases"]:
        lines.append("")
        lines.append("失败用例（展示前 " + str(min(len(summary["failed_cases"]), 10)) + " 条，共 " + str(summary["failed_total"]) + " 条）：")
        lines.append("")
        lines.append("| 用例 | 工具 | 优先级 | 原因 |")
        lines.append("| --- | --- | --- | --- |")
        for row in summary["failed_cases"][:10]:
            reason = str(row.get("reason") or "").replace("|", "/")
            lines.append("| " + row["id"] + " | " + row["tool"] + " | " + str(row.get("priority", "-")) + " | " + reason + " |")
    lines.append("")
    lines.append("运行记录：" + run_url)
    lines.append("构件：" + artifact + "（保留 30 天），HTML 报告见构件内 report.html。")
    lines.append("")
    lines.append("<!-- 本评论由评测流水线自动维护：同一 PR 内按隐藏标记查找并更新，不重复新增。 -->")
    return "\n".join(lines) + "\n"


def render_html(summary: dict, run_url: str) -> str:
    rows = []
    for tool, bucket in sorted(summary["per_tool"].items()):
        rate = bucket["passed"] / bucket["cases"] if bucket["cases"] else 0
        rows.append(
            "<tr><td>{}</td><td>{}</td><td>{}</td><td>{:.1%}</td></tr>".format(
                html.escape(tool), bucket["cases"], bucket["passed"], rate
            )
        )
    failed_rows = []
    for row in summary["failed_cases"]:
        failed_rows.append(
            "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
                html.escape(row["id"]),
                html.escape(row["tool"]),
                html.escape(str(row.get("priority", "-"))),
                html.escape(str(row.get("reason", ""))[:180]),
            )
        )
    checks = []
    for check in summary.get("checks", []):
        mark = "PASS" if check.get("passed") else "FAIL"
        checks.append(
            "<tr><td>{}</td><td>{}</td><td>{}</td><td class=\"{}\">{}</td></tr>".format(
                html.escape(check.get("name", "")),
                html.escape(str(check.get("expectation", ""))),
                html.escape(str(check.get("actual", ""))[:120]),
                "ok" if check.get("passed") else "bad",
                mark,
            )
        )
    verdict = "通过" if summary["gate"] == "pass" else "未通过"
    badge = "pass" if summary["gate"] == "pass" else "fail"
    return "<!DOCTYPE html>\n<html lang=\"zh-CN\">\n<head>\n<meta charset=\"utf-8\" />\n<title>评测报告 " + html.escape(summary["suite"]) + " " + html.escape(summary["commit"]) + "</title>\n<style>\n" + (
        'body{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;margin:32px;color:#1f2328}'
        'h1{font-size:22px}.meta{color:#57606a;font-size:13px;line-height:1.7}'
        '.card{border:1px solid #d0d7de;border-radius:8px;padding:16px;margin:16px 0}'
        '.badge{display:inline-block;padding:2px 10px;border-radius:12px;color:#fff;font-size:13px}'
        '.pass{background:#1a7f37}.fail{background:#cf222e}'
        'table{border-collapse:collapse;width:100%;font-size:13px}'
        'th,td{border:1px solid #d0d7de;padding:6px 8px;text-align:left}'
        'th{background:#f6f8fa}'
        'td.ok{color:#1a7f37;font-weight:600}td.bad{color:#cf222e;font-weight:600}'
    ) + "\n</style>\n</head>\n<body>\n<h1>评测报告</h1>\n<p class=\"meta\">结论：<span class=\"badge " + badge + "\">" + verdict + "</span><br />\n套件 " + html.escape(summary["suite"]) + " · 触发 " + html.escape(summary["event"]) + " · 提交 " + html.escape(summary["commit"]) + " · 运行 " + html.escape(summary["run_id"]) + "<br />\n用例 " + str(summary["cases"]) + " · 通过 " + str(summary["passed"]) + " · 失败 " + str(summary["failed"]) + " · P0 护栏 " + str(summary["p0_cases"]) + "（失败 " + str(summary["p0_failed"]) + "）<br />\n评测耗时 " + str(summary.get("elapsed_seconds", "-")) + " 秒 · <a href=\"" + html.escape(run_url) + "\">运行记录</a></p>\n" + (
        '<div class="card"><h2>判定项</h2><table><tr><th>检查</th><th>期望</th><th>实测</th><th>结果</th></tr>' + "".join(checks) + "</table></div>\n"
        '<div class="card"><h2>分工具</h2><table><tr><th>工具</th><th>用例</th><th>通过</th><th>通过率</th></tr>' + "".join(rows) + "</table></div>\n"
        '<div class="card"><h2>失败用例（前 ' + str(len(summary["failed_cases"])) + ' 条 / 共 ' + str(summary["failed_total"]) + ' 条）</h2>\n'
        '<table><tr><th>用例</th><th>工具</th><th>优先级</th><th>原因</th></tr>' + ("".join(failed_rows) or '<tr><td colspan="4">无</td></tr>') + "</table></div>\n"
    ) + "</body>\n</html>\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="生成报告")
    ap.add_argument("--results", default="artifacts/results.jsonl")
    ap.add_argument("--gate-json", default="artifacts/gate.json")
    ap.add_argument("--meta", default="artifacts/run-meta.json")
    ap.add_argument("--html", default="artifacts/report.html")
    ap.add_argument("--markdown", default="artifacts/comment.md")
    ap.add_argument("--summary", default="artifacts/summary.json")
    ap.add_argument("--run-url", default="")
    ap.add_argument("--artifact", default="eval-report")
    args = ap.parse_args(argv)
    results = read_jsonl(args.results) if Path(args.results).exists() else []
    gate = _load_gate(args.gate_json)
    meta = _load_meta(args.meta)
    meta.setdefault("run_id", ci_meta()["run_id"])
    meta.setdefault("short_sha", ci_meta()["short_sha"])
    meta.setdefault("event", ci_meta()["event"])
    summary = summarize(results, gate, meta)
    Path(args.markdown).parent.mkdir(parents=True, exist_ok=True)
    Path(args.markdown).write_text(render_markdown(summary, args.run_url, args.artifact), encoding="utf-8")
    Path(args.html).write_text(render_html(summary, args.run_url), encoding="utf-8")
    write_json(args.summary, summary)
    print_kv(html=args.html, markdown=args.markdown, cases=summary["cases"], failed=summary["failed"], gate=summary["gate"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
