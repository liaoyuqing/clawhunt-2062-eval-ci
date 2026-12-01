"""夜间全量失败时调用站内通知接口桩（正式环境换成站内通知服务地址）。"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

from evalkit.common import ci_meta, print_kv, write_json


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="失败通知（接口桩）")
    ap.add_argument("--url", default=os.environ.get("NOTIFY_URL", "http://notify-stub:8080/notify"))
    ap.add_argument("--suite", default="full")
    ap.add_argument("--failed-cases", type=int, default=0)
    ap.add_argument("--reason", default="")
    ap.add_argument("--gate", default="artifacts/gate.json")
    ap.add_argument("--out", default="artifacts/notify.json")
    args = ap.parse_args(argv)
    meta = ci_meta()
    if os.path.exists(args.gate):
        try:
            with open(args.gate, encoding="utf-8") as f:
                gate = json.load(f)
            if not args.failed_cases:
                args.failed_cases = int(gate.get("failed_total") or gate.get("p0", {}).get("failed") or 0)
            if not args.reason:
                failed_checks = [c["name"] for c in gate.get("checks", []) if not c.get("passed")]
                args.reason = "未通过的判定项：" + "、".join(failed_checks) if failed_checks else "评测未通过"
        except Exception:
            pass
    run_url = f"{meta['server_url']}/{meta['repository']}/actions/runs/{meta['run_id']}"
    payload = {
        "source": "eval-pipeline",
        "suite": args.suite,
        "run_id": meta["run_id"],
        "run_url": run_url,
        "failed_cases": args.failed_cases,
        "reason": args.reason or "评测未通过",
        "owner": "eval-oncall",
        "sent_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(args.url, data=body, method="POST")
    req.add_header("content-type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            receipt = resp.read().decode("utf-8", "replace")
            status = resp.status
    except urllib.error.URLError as exc:
        print_kv(notify="failed", error=str(exc), url=args.url)
        write_json(args.out, {"ok": False, "payload": payload, "error": str(exc)})
        return 1
    write_json(args.out, {"ok": True, "status": status, "payload": payload, "receipt": receipt})
    print_kv(notify="sent", status=status, receipt=receipt, run_url=run_url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
