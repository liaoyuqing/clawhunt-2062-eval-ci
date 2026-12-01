"""在 PR 中发布或更新评测摘要评论（同一 PR 只保留一条）。

做法：按隐藏标记 COMMENT_MARKER 在 issues/{n}/comments 里查找已有评论，
命中则 PATCH 更新，未命中才 POST 新建。评论 id 与动作写入 artifacts/comment.json。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from evalkit.common import print_kv, write_json

API = os.environ.get("GITHUB_API_URL", "https://api.github.com")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
REPO = os.environ.get("GITHUB_REPOSITORY", "")


def _request(method: str, path: str, payload: dict | None = None) -> tuple[int, object]:
    url = API.rstrip("/") + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("accept", "application/vnd.github+json")
    req.add_header("x-github-api-version", "2022-11-28")
    req.add_header("user-agent", "eval-pipeline")
    if TOKEN:
        req.add_header("authorization", "Bearer " + TOKEN)
    if data is not None:
        req.add_header("content-type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise SystemExit(f"GitHub API {method} {path} 失败：{exc.code} {detail}") from exc


def list_comments(repo: str, pr: int) -> list[dict]:
    comments: list[dict] = []
    page = 1
    while True:
        status, payload = _request("GET", f"/repos/{repo}/issues/{pr}/comments?per_page=100&page={page}")
        if status != 200 or not isinstance(payload, list):
            break
        comments.extend(payload)
        if len(payload) < 100:
            break
        page += 1
    return comments


def find_marker_comment(comments: list[dict], marker: str) -> dict | None:
    hits = [c for c in comments if marker in (c.get("body") or "")]
    if not hits:
        return None
    return sorted(hits, key=lambda c: c.get("id", 0))[0]


def upsert(repo: str, pr: int, body: str, marker: str) -> dict:
    comments = list_comments(repo, pr)
    existing = find_marker_comment(comments, marker)
    if existing:
        _, payload = _request("PATCH", f"/repos/{repo}/issues/comments/{existing['id']}", {"body": body})
        action = "updated"
        comment = payload if isinstance(payload, dict) else {}
    else:
        _, payload = _request("POST", f"/repos/{repo}/issues/{pr}/comments", {"body": body})
        action = "created"
        comment = payload if isinstance(payload, dict) else {}
    return {
        "action": action,
        "id": comment.get("id"),
        "html_url": comment.get("html_url"),
        "updated_at": comment.get("updated_at"),
        "comments_before": len(comments),
        "comments_after": len(comments) + (0 if existing else 1),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="发布/更新 PR 评测评论")
    ap.add_argument("--pr", type=int, default=int(os.environ.get("PR_NUMBER", "0")))
    ap.add_argument("--markdown", default="artifacts/comment.md")
    ap.add_argument("--out", default="artifacts/comment.json")
    ap.add_argument("--marker", default="<!-- eval-report-comment -->")
    args = ap.parse_args(argv)
    if not args.pr:
        print("[comment] 非 PR 事件，跳过评论")
        write_json(args.out, {"skipped": True, "reason": "not a pull request"})
        return 0
    if not TOKEN or not REPO:
        print("[comment] 缺少 GITHUB_TOKEN/GITHUB_REPOSITORY，跳过评论")
        write_json(args.out, {"skipped": True, "reason": "missing token or repository"})
        return 1
    body = Path(args.markdown).read_text(encoding="utf-8")
    if args.marker not in body:
        raise SystemExit("摘要正文缺少隐藏标记，拒绝发布（否则会导致评论重复新增）")
    result = upsert(REPO, args.pr, body, args.marker)
    result.update({"pr": args.pr, "repo": REPO})
    write_json(args.out, result)
    print_kv(action=result["action"], id=result["id"], url=result["html_url"], comments_after=result["comments_after"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
