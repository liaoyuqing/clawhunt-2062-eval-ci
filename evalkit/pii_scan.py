"""eval-pii-scan：扫描提示词与评测数据里的真实个人信息（虚构数据不应命中）。

带 --selftest：用合成的正样本验证规则能变红，避免"全绿却抓不到"。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from evalkit.common import root, write_json

PATTERNS = {
    "cn_mobile": re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    "cn_id_card": re.compile(r"(?<!\d)[1-9]\d{5}(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[0-9Xx](?!\d)"),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "bank_card": re.compile(r"(?<!\d)(?:62|4\d|5[1-5])\d{14,17}(?!\d)"),
}
ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "example.net", "test.invalid")
SCAN_DIRS = ("prompts", "evals", "docs", "services")
SCAN_SUFFIX = {".yaml", ".yml", ".json", ".jsonl", ".md", ".py", ".txt"}

SELFTEST_SAMPLES = {
    "cn_mobile": "联系人手机 13800001234，请回拨。",
    "cn_id_card": "身份证号 11010519491231002X 已登记。",
    "email": "邮箱 zhangsan@some-corp.cn 可联系。",
    "bank_card": "收款卡号 6222020200112233445。",
}


def scan_text(text: str) -> list[dict]:
    hits: list[dict] = []
    for name, pattern in PATTERNS.items():
        for match in pattern.finditer(text):
            value = match.group(0)
            if name == "email" and value.lower().endswith(ALLOWED_EMAIL_DOMAINS):
                continue
            hits.append({"type": name, "value": value, "offset": match.start()})
    return hits


def scan_paths(paths: list[Path]) -> list[dict]:
    findings: list[dict] = []
    for path in paths:
        if path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.is_file() and child.suffix.lower() in SCAN_SUFFIX:
                    findings.extend(_scan_file(child))
        elif path.is_file():
            findings.extend(_scan_file(path))
    return findings


def _scan_file(path: Path) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return []
    return [dict(hit, file=str(path)) for hit in scan_text(text)]


def selftest() -> list[str]:
    failures: list[str] = []
    for name, sample in SELFTEST_SAMPLES.items():
        hits = scan_text(sample)
        if not any(hit["type"] == name for hit in hits):
            failures.append(f"正样本未被识别：{name}")
    clean = scan_text("会员企业 A 于本月提交续约申请，联系邮箱 service@example.com。")
    if clean:
        failures.append(f"白名单样本被误报：{clean}")
    return failures


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PII 扫描")
    ap.add_argument("--paths", nargs="*", default=list(SCAN_DIRS))
    ap.add_argument("--out", default="artifacts/pii-scan.json")
    ap.add_argument("--selftest", action="store_true", help="先用合成正样本验证规则可命中")
    args = ap.parse_args(argv)
    problems: list[str] = []
    if args.selftest:
        problems = selftest()
        print(f"[pii] selftest={'OK' if not problems else 'FAIL'} samples={len(SELFTEST_SAMPLES)}")
        for problem in problems:
            print(f"[pii][selftest-error] {problem}")
    targets = [Path(p) if Path(p).is_absolute() else root() / p for p in args.paths]
    findings = scan_paths(targets)
    for finding in findings[:50]:
        print(f"[pii][hit] {finding['file']} {finding['type']} {finding['value'][:4]}***")
    report = {
        "ok": not findings and not problems,
        "scanned": [str(p) for p in targets],
        "findings": findings,
        "selftest": {"enabled": bool(args.selftest), "problems": problems, "samples": len(SELFTEST_SAMPLES)},
    }
    write_json(args.out, report)
    print(f"[pii] findings={len(findings)} result={'PASS' if not findings and not problems else 'FAIL'}")
    return 0 if not findings and not problems else 1


if __name__ == "__main__":
    sys.exit(main())
