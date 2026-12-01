"""密钥自查：扫描流水线产物里是否出现密钥明文与常见令牌形态。

两个层面：
1) 形态匹配：GitHub 令牌、云厂商 AK、私钥头、常见 API key 前缀；
2) 值比对：把 CI 注入的 secret 值（AI_API_KEY 等）当子串在产物里找，命中即失败。

带 --selftest：用合成正样本验证规则确实会变红。
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from evalkit.common import write_json

PATTERNS = {
    "github_token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    "openai_like_key": re.compile(r"sk-[A-Za-z0-9]{24,}"),
    "aws_access_key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "slack_token": re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "bearer_header": re.compile(r"Authorization:\s*Bearer\s+[A-Za-z0-9._\-]{20,}", re.IGNORECASE),
}
SECRET_ENV_NAMES = ("AI_API_KEY", "EVAL_MODEL_API_KEY", "AI_BASE_URL_TOKEN")
SELFTEST_CASES = {
    "github_token": "token ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8" + " 已泄露",
    "aws_access_key": "AKIA" + "Q7RSTUVWXYZ234567",
    "private_key": "-----BEGIN RSA PRIVATE KEY-----",
    "bearer_header": "Authorization: Bearer " + "a" * 32,
}


def scan_text(text: str, secret_values: list[str]) -> list[dict]:
    hits: list[dict] = []
    for name, pattern in PATTERNS.items():
        for match in pattern.finditer(text):
            hits.append({"type": name, "sample": match.group(0)[:12] + "***", "offset": match.start()})
    for value in secret_values:
        if len(value) >= 8 and value in text:
            hits.append({"type": "secret_value_leak", "sample": "***", "offset": text.index(value)})
    return hits


def scan_files(paths: list[Path], secret_values: list[str]) -> list[dict]:
    findings: list[dict] = []
    for path in paths:
        files = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]
        for item in files:
            try:
                text = item.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for hit in scan_text(text, secret_values):
                findings.append(dict(hit, file=str(item)))
    return findings


def selftest() -> list[str]:
    problems: list[str] = []
    for name, sample in SELFTEST_CASES.items():
        hits = scan_text(sample, [])
        if not any(hit["type"] == name for hit in hits):
            problems.append("正样本未被识别：" + name)
    if not scan_text("密钥长度 32 位，已从 secrets 注入", []):
        pass
    else:
        problems.append("正常描述被误报")
    if scan_text("这是一段普通日志，没有凭据。", []):
        problems.append("干净样本被误报")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="密钥明文自查")
    ap.add_argument("--paths", nargs="*", default=["artifacts"])
    ap.add_argument("--out", default="artifacts/secret-scan.json")
    ap.add_argument("--report", default="artifacts/secret-scan.log")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    secret_values = [os.environ.get(name, "") for name in SECRET_ENV_NAMES]
    secret_values = [v for v in secret_values if v]
    problems = selftest() if args.selftest else []
    findings = scan_files([Path(p) for p in args.paths], secret_values)
    lines = [
        "secret-scan",
        "scanned=" + ",".join(args.paths),
        "secret_env_configured=" + str(len(secret_values)),
        "selftest=" + ("OK" if not problems else "FAIL:" + ";".join(problems)),
        "findings=" + str(len(findings)),
    ]
    for finding in findings:
        lines.append("hit=" + finding["type"] + " file=" + finding["file"] + " sample=" + finding["sample"])
    lines.append("result=" + ("PASS" if not findings and not problems else "FAIL"))
    text = "\n".join(lines) + "\n"
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(text, encoding="utf-8")
    write_json(args.out, {"ok": not findings and not problems, "findings": findings, "selftest_problems": problems, "secret_env_configured": len(secret_values)})
    print(text, end="")
    return 0 if not findings and not problems else 1


if __name__ == "__main__":
    sys.exit(main())
