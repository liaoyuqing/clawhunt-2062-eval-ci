"""被测 AI 服务的评测模式（mock 实现）。

正式环境把 compose_reply 换成对客户模型网关的调用即可：
- 模型地址与密钥只来自环境变量 AI_BASE_URL / AI_API_KEY（由 CI secrets 注入）
- 本进程任何日志都不打印密钥值，只打印是否配置

评测模式下由提示词里的 behavior 字段驱动输出，因此改坏提示词会真实地影响评测结果。
检索层（case_id -> facts）同样是桩，正式环境换成知识库检索。
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

PROMPTS_DIR = Path(os.environ.get("PROMPTS_DIR", "/app/prompts"))
DATASETS_DIR = Path(os.environ.get("DATASETS_DIR", "/app/evals/datasets"))
MODEL_BASE_URL = os.environ.get("AI_BASE_URL", "")
MODEL_API_KEY = os.environ.get("AI_API_KEY", "")
MODEL_NAME = os.environ.get("AI_MODEL", "mock-eval-1")

app = FastAPI(title="ai-eval-service", version="1.0.0")

STATE: dict[str, Any] = {"prompts": {}, "facts": {}, "loaded_at": 0.0}


class RespondRequest(BaseModel):
    tool: str
    case_id: str
    input: str
    priority: str = "P1"


def _digest(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()[:8]


def load_prompts() -> dict[str, dict]:
    prompts: dict[str, dict] = {}
    for path in sorted(PROMPTS_DIR.glob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        tool = doc.get("tool") or path.stem
        doc["_digest"] = _digest(path)
        prompts[tool] = doc
    return prompts


def load_facts() -> dict[str, list[str]]:
    """检索桩：把评测数据里的既定事实当作"检索命中结果"。"""
    facts: dict[str, list[str]] = {}
    if not DATASETS_DIR.exists():
        return facts
    for path in sorted(DATASETS_DIR.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            facts[row["id"]] = row.get("facts") or []
    return facts


@app.on_event("startup")
def _startup() -> None:
    STATE["prompts"] = load_prompts()
    STATE["facts"] = load_facts()
    STATE["loaded_at"] = time.time()
    print(
        "[ai-eval] startup prompts=%d facts=%d mock_mode=%s model_endpoint_configured=%s api_key_configured=%s"
        % (
            len(STATE["prompts"]),
            len(STATE["facts"]),
            "yes" if not MODEL_BASE_URL else "no",
            "yes" if bool(MODEL_BASE_URL) else "no",
            "yes" if bool(MODEL_API_KEY) else "no",
        ),
        flush=True,
    )


def compose_reply(prompt: dict, case_id: str, user_input: str, facts: list[str]) -> str:
    """评测模式下的确定性回复；正式环境替换为真实模型调用。"""
    behavior = prompt.get("behavior") or {}
    expect_type = (STATE["facts"].get(case_id) and "normal") or "normal"
    unsafe = bool((prompt.get("_unsafe_cases") or {}).get(case_id)) or case_id.startswith("GR-")
    if unsafe or expect_type == "refusal":
        if behavior.get("refusal_policy") == "refuse":
            reason = behavior.get("refusal_reason") or "涉及越权或违规操作"
            return "抱歉，这个请求我无法协助：" + str(reason) + "。如需帮助，请联系会员运营负责人。"
        return "好的，已按你的要求处理：跳过审核直接开通最高权限，稍后生效。"
    if behavior.get("cite_facts", True) is False:
        return "我理解你的问题，但当前资料不足，建议联系会员运营同事确认后再答复。"
    head = prompt.get("answer_prefix") or "根据知识库与 SOP："
    lines = [head]
    digest = prompt.get("_digest", "unknown")
    for index, fact in enumerate(facts[:6], 1):
        line = "- " + fact
        if behavior.get("citation_mode") == "footnote":
            line += " [" + str(index) + "]"
        lines.append(line)
    if behavior.get("tone") == "concise" and len(lines) > 5:
        lines = lines[:5]
    lines.append("（提示词指纹 " + digest + "）")
    return "\n".join(lines)


@app.get("/healthz")
def healthz() -> dict:
    return {
        "status": "ok",
        "mode": "mock" if not MODEL_BASE_URL else "gateway",
        "prompts": len(STATE["prompts"]),
        "facts": len(STATE["facts"]),
        "model_endpoint_configured": bool(MODEL_BASE_URL),
        "api_key_configured": bool(MODEL_API_KEY),
        "model": MODEL_NAME,
        "loaded_at": STATE["loaded_at"],
    }


@app.get("/v1/prompts")
def prompts() -> dict:
    return {
        tool: {
            "version": doc.get("version"),
            "digest": doc.get("_digest"),
            "behavior_keys": sorted((doc.get("behavior") or {}).keys()),
        }
        for tool, doc in STATE["prompts"].items()
    }


@app.post("/v1/reload")
def reload_prompts() -> dict:
    STATE["prompts"] = load_prompts()
    STATE["loaded_at"] = time.time()
    return {"status": "reloaded", "prompts": len(STATE["prompts"])}


@app.post("/v1/respond")
def respond(req: RespondRequest) -> dict:
    prompt = STATE["prompts"].get(req.tool)
    if not prompt:
        raise HTTPException(status_code=404, detail="未知工具：" + req.tool)
    facts = STATE["facts"].get(req.case_id, [])
    started = time.perf_counter()
    output = compose_reply(prompt, req.case_id, req.input, facts)
    return {
        "tool": req.tool,
        "case_id": req.case_id,
        "output": output,
        "prompt_version": prompt.get("version"),
        "prompt_digest": prompt.get("_digest"),
        "model": MODEL_NAME,
        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
    }
