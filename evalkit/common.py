"""公共工具：路径解析、YAML/JSONL 读写、提示词指纹、CI 元数据。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Iterable

import yaml

DEFAULT_ROOT = Path(__file__).resolve().parents[1]


def root() -> Path:
    """返回工程根目录（容器内由 EVAL_ROOT 指定）。"""
    return Path(os.environ.get("EVAL_ROOT", str(DEFAULT_ROOT))).resolve()


def load_yaml(path: str | Path) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def read_jsonl(path: str | Path) -> list[dict]:
    rows: list[dict] = []
    with open(path, "r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line or line.startswith("//"):
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:  # pragma: no cover - 数据错时直接报错
                raise ValueError(f"{path}:{lineno} 不是合法 JSON：{exc}") from exc
    return rows


def write_jsonl(path: str | Path, rows: Iterable[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_json(path: str | Path, payload: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def prompt_paths() -> list[Path]:
    return sorted((root() / "prompts").glob("*.yaml"))


def prompt_digest(path: str | Path) -> str:
    """提示词文件内容指纹（8 位短摘要，用于把 run 与提示词版本对上）。"""
    data = Path(path).read_bytes()
    return hashlib.sha256(data).hexdigest()[:8]


def load_prompts() -> dict[str, dict]:
    """读取 prompts/ 下全部工具提示词，键为工具名。"""
    out: dict[str, dict] = {}
    for path in prompt_paths():
        doc = load_yaml(path) or {}
        tool = doc.get("tool") or path.stem
        doc["_path"] = str(path.relative_to(root()))
        doc["_digest"] = prompt_digest(path)
        out[tool] = doc
    return out


def ci_meta() -> dict:
    """从 GitHub Actions 环境变量取本次运行标识（本地运行时为本地值）。"""
    return {
        "repository": os.environ.get("GITHUB_REPOSITORY", "local/repo"),
        "sha": os.environ.get("GITHUB_SHA", "local"),
        "short_sha": os.environ.get("GITHUB_SHA", "local")[:7],
        "ref": os.environ.get("GITHUB_REF_NAME", "local"),
        "event": os.environ.get("GITHUB_EVENT_NAME", "local"),
        "run_id": os.environ.get("GITHUB_RUN_ID", "0"),
        "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT", "1"),
        "server_url": os.environ.get("GITHUB_SERVER_URL", ""),
        "workflow": os.environ.get("GITHUB_WORKFLOW", "eval"),
    }


def load_suite_config() -> dict:
    return load_yaml(root() / "evals" / "suites.yaml") or {}


def load_baseline() -> dict:
    return load_yaml(root() / "evals" / "baseline.json") or {}


def print_kv(**kw: Any) -> None:
    """统一日志格式，方便日志检索与人工核对。"""
    for key, value in kw.items():
        print(f"[eval] {key}={value}")


def gh_output(**kw: Any) -> None:
    """写入 GitHub Actions 的 step output（$GITHUB_OUTPUT）。"""
    target = os.environ.get("GITHUB_OUTPUT")
    lines = [f"{k}={v}" for k, v in kw.items()]
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    for line in lines:
        print(f"[output] {line}")
