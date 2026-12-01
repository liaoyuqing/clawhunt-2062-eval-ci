"""站内通知接口桩：接收评测流水线的失败通知并落盘，便于取证。"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

DATA_DIR = Path(os.environ.get("NOTIFY_DATA_DIR", "/data"))
LOG = DATA_DIR / "notify.log"

app = FastAPI(title="notify-stub", version="1.0.0")


class Notice(BaseModel):
    source: str = "unknown"
    suite: str = "unknown"
    run_id: str = "0"
    run_url: str = ""
    failed_cases: int = 0
    reason: str = ""
    owner: str = ""
    sent_at: str = ""


@app.on_event("startup")
def _startup() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG.touch(exist_ok=True)
    print("[notify-stub] listening, log=" + str(LOG), flush=True)


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok", "log": str(LOG), "lines": len(LOG.read_text(encoding="utf-8").splitlines()) if LOG.exists() else 0}


@app.post("/notify", status_code=202)
def notify(notice: Notice) -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    receipt = {"received_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **notice.model_dump()}
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(receipt, ensure_ascii=False) + "\n")
    print("[notify-stub] accepted suite=" + notice.suite + " run_id=" + notice.run_id, flush=True)
    return {"status": "accepted", "log": str(LOG)}


@app.get("/notify/log")
def read_log() -> dict:
    if not LOG.exists():
        return {"lines": []}
    rows = [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {"lines": rows}
