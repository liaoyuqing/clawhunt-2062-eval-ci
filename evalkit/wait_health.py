"""等待被测服务健康检查通过（docker compose 起服务后调用）。"""
from __future__ import annotations

import argparse
import sys
import time
import urllib.error
import urllib.request

from evalkit.common import print_kv


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="等待服务健康")
    ap.add_argument("--url", default="http://ai-eval:8080/healthz")
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--interval", type=float, default=2.0)
    args = ap.parse_args(argv)
    deadline = time.time() + args.timeout
    last = ""
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(args.url, timeout=5) as resp:
                body = resp.read().decode("utf-8", "replace")
                print_kv(health="ok", url=args.url, body=body[:200])
                return 0
        except (urllib.error.URLError, TimeoutError) as exc:
            last = str(exc)
        time.sleep(args.interval)
    print_kv(health="timeout", url=args.url, error=last)
    return 1


if __name__ == "__main__":
    sys.exit(main())
