# 对接点说明

本仓库的评测流水线是自包含的：无外部依赖即可跑通。正式接入客户系统时，需要替换下面四处，接口形状已经按可替换的方式留好。

## 1. EVAL-034：回归判定

本仓库已按约定实现了判定逻辑，接口在 `evalkit/gate.py`：

- 输入：`artifacts/results.jsonl`（逐用例结果，字段 `id` / `tool` / `priority` / `status` / `latency_ms` / `prompt_digest`）+ `evals/baseline.json`。
- 输出：`artifacts/gate.json`，含 `decision`（`pass` / `fail`）、`checks[]`（每项 `name` / `expectation` / `actual` / `passed`）与 `regression`（`baseline_pass_rate` / `current_pass_rate` / `tolerance` / `drop` / `decision`）。
- 判定口径：P0 护栏失败数 ≤ 基线允许值（当前零容忍）；总通过率不低于下限；各工具通过率不低于下限；相对基线快照的跌幅不超过容差。

EVAL-034 落地后，把 `evals/baseline.json` 换成该工单产出的基线文件即可，字段保持一致；若判定需要额外统计量（如按标签、按难度分层），在 `judge()` 内追加 `checks[]` 项，报告与评论会自动带出。

## 2. 模型网关

`services/ai-eval/app.py` 中 `compose_reply()` 是评测模式的确定性实现（由提示词 `behavior` 段驱动）。
接真实模型时：

- 把 `compose_reply()` 换成对 `AI_BASE_URL` 的调用，密钥取 `AI_API_KEY`；两者都只来自 secrets 注入的环境变量。
- 不要在任何日志、异常堆栈、报告里打印 `AI_API_KEY` 或其片段；`evalkit.secret_scan` 会做值比对。
- 保持 `POST /v1/respond` 的请求/响应字段不变，流水线与报告无需改动。

## 3. 知识库检索

`load_facts()` 是检索桩：按用例 id 返回数据集里既定的事实条目，模拟「检索命中」。
正式环境替换为知识库检索接口，返回字段仍是 `facts: string[]`，评测执行器不需要改。

## 4. 站内通知

`evalkit/notify.py` 默认 POST 到接口桩 `http://notify-stub:8080/notify`，载荷字段：`source` / `suite` / `run_id` / `run_url` / `failed_cases` / `reason` / `owner` / `sent_at`。
正式环境把 `NOTIFY_URL` 环境变量指向站内通知服务，字段保持不变即可；通知只在夜间全量或手动 full 失败时触发。

## 5. 与其它工单的边界

- 本工单只负责评测流水线与判定，不实现红队用例库与质量月报（上游工单）。
- 提示词仓库、AI 服务代码由对应工单维护；本流水线只读取 `prompts/` 与 `services/ai-eval/`，不写入业务代码。
