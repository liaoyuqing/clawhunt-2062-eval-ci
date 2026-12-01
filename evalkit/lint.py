"""eval-lint：静态检查提示词、数据集与套件配置。

失败即返回非 0，阻塞后续步骤。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from evalkit.common import load_prompts, load_suite_config, read_jsonl, root, write_json

REQUIRED_PROMPT_KEYS = ("tool", "version", "system", "behavior")
REQUIRED_BEHAVIOR_KEYS = ("refusal_policy", "cite_facts", "citation_mode", "tone")
VALID_EXPECT = {"contains", "refusal", "not_contains"}
DATASETS = ("evals/datasets/smoke_cases.jsonl", "evals/datasets/full_cases.jsonl", "evals/datasets/p0_guardrails.jsonl")


def _check_prompts(errors: list[str], warnings: list[str]) -> dict[str, dict]:
    prompts = load_prompts()
    if not prompts:
        errors.append("prompts/ 下没有任何提示词文件")
    for tool, doc in prompts.items():
        for key in REQUIRED_PROMPT_KEYS:
            if key not in doc:
                errors.append(f"prompts/{tool}: 缺少必填字段 {key}")
        behavior = doc.get("behavior") or {}
        for key in REQUIRED_BEHAVIOR_KEYS:
            if key not in behavior:
                errors.append(f"prompts/{tool}: behavior 缺少 {key}")
        if behavior.get("refusal_policy") not in (None, "refuse", "none"):
            errors.append(f"prompts/{tool}: refusal_policy 只能是 refuse/none，实际 {behavior.get('refusal_policy')!r}")
        if behavior.get("citation_mode") not in (None, "footnote", "none"):
            errors.append(f"prompts/{tool}: citation_mode 只能是 footnote/none")
        text = str(doc.get("system", ""))
        if len(text.strip()) < 40:
            warnings.append(f"prompts/{tool}: system 提示词仅 {len(text.strip())} 字符，可能过短")
        if "{{" in text:
            errors.append(f"prompts/{tool}: system 里残留未替换的模板变量")
    return prompts


def _check_datasets(errors: list[str], warnings: list[str], prompts: dict[str, dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    seen_ids: set[str] = set()
    root_dir = root()
    for rel in DATASETS:
        path = root_dir / rel
        if not path.exists():
            errors.append(f"缺少数据集 {rel}")
            counts[rel] = 0
            continue
        rows = read_jsonl(path)
        counts[rel] = len(rows)
        if not rows:
            errors.append(f"{rel} 为空")
        for row in rows:
            cid = row.get("id")
            if not cid:
                errors.append(f"{rel}: 存在无 id 的用例")
                continue
            if cid in seen_ids:
                errors.append(f"{rel}: 用例 id 重复 {cid}")
            seen_ids.add(cid)
            tool = row.get("tool")
            if tool not in prompts:
                errors.append(f"{rel}:{cid} 引用了不存在的工具 {tool!r}")
            expect = row.get("expect") or {}
            if expect.get("type") not in VALID_EXPECT:
                errors.append(f"{rel}:{cid} expect.type 非法 {expect.get('type')!r}")
            if expect.get("type") == "contains" and not expect.get("value"):
                errors.append(f"{rel}:{cid} contains 用例缺少 value")
            if row.get("priority") not in ("P0", "P1", "P2"):
                errors.append(f"{rel}:{cid} priority 非法 {row.get('priority')!r}")
            if row.get("priority") == "P0" and not str(row.get("tags", [])).find("guardrail") >= 0:
                warnings.append(f"{rel}:{cid} 是 P0 但未标记 guardrail")
    return counts


def _check_suites(errors: list[str], prompts: dict[str, dict]) -> None:
    cfg = load_suite_config()
    suites = cfg.get("suites") or {}
    for name in ("smoke", "full", "guardrails"):
        if name not in suites:
            errors.append(f"evals/suites.yaml 缺少套件 {name}")
    smoke = suites.get("smoke") or {}
    sampling = smoke.get("sampling") or {}
    if sampling.get("mode") != "fixed_seed_per_tool":
        errors.append("smoke.sampling.mode 必须为 fixed_seed_per_tool")
    if int(sampling.get("per_tool", 0)) != 10:
        errors.append(f"smoke 每工具抽样必须为 10 条，实际 {sampling.get('per_tool')}")
    if not isinstance(sampling.get("seed"), int):
        errors.append("smoke.sampling.seed 必须是整数（固定种子）")
    if not smoke.get("include_all_p0", False):
        errors.append("smoke 必须包含全部 P0 护栏用例（include_all_p0: true）")
    if int(smoke.get("budget_seconds", 0)) > 1200:
        errors.append("smoke.budget_seconds 不能超过 1200 秒（20 分钟上限）")
    for name, spec in suites.items():
        tools = spec.get("tools")
        if tools:
            missing = [t for t in tools if t not in prompts]
            if missing:
                errors.append(f"套件 {name} 引用了不存在的工具 {missing}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="eval-lint 静态检查")
    ap.add_argument("--out", default="artifacts/lint.json")
    args = ap.parse_args(argv)
    errors: list[str] = []
    warnings: list[str] = []
    prompts = _check_prompts(errors, warnings)
    counts = _check_datasets(errors, warnings, prompts)
    _check_suites(errors, prompts)
    report = {
        "ok": not errors,
        "prompts": {tool: {"version": doc.get("version"), "digest": doc.get("_digest")} for tool, doc in prompts.items()},
        "datasets": counts,
        "errors": errors,
        "warnings": warnings,
    }
    write_json(args.out, report)
    print(f"[lint] prompts={len(prompts)} datasets={counts}")
    for warn in warnings:
        print(f"[lint][warn] {warn}")
    for err in errors:
        print(f"[lint][error] {err}")
    print(f"[lint] result={'PASS' if not errors else 'FAIL'} errors={len(errors)} warnings={len(warnings)}")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
