# 会员空间平台 · 回归评测接入 CI

评测流水线：PR 冒烟集、夜间全量与合并拦截。工作流文件 `.github/workflows/eval.yml`（GitHub Actions 语法），
在客户云内的自托管 runner 上执行，评测数据与被测服务不出客户网络；本仓库在 GitHub 托管 `ubuntu-latest` 上真跑取证。

## 这套仓库解决什么

- **PR 拦截**：改动 `prompts/`、`services/ai-eval/`、`evals/` 时自动跑冒烟集（每个工具固定种子抽 10 条 + 全部 P0 护栏用例），
  失败即红灯，配合分支保护的 required status check 挡住合并。
- **夜间全量**：每天 02:00（Asia/Shanghai）跑全量回归，失败时调用站内通知接口桩通知负责人。
- **手动指定套件**：`workflow_dispatch` 可选 `smoke` / `full` / `guardrails`，并可按工具清单过滤。
- **同一 PR 重复推送**：只维护一条评测评论（按隐藏标记查找后更新，不重复新增）；新提交会取消该 PR 的旧运行。
- **日志不落密钥**：模型地址与密钥只从 CI secrets 注入环境变量，流水线自带密钥明文自查，命中即失败。

## 目录结构

```
.github/workflows/eval.yml    评测流水线（三段触发、固定步骤序列、构件与评论）
prompts/                      5 个 AI 工具的提示词（behavior 段驱动评测模式下的行为）
evals/suites.yaml             套件与抽样配置（固定种子、每工具 10 条、含全部 P0、冒烟预算 1200 秒）
evals/datasets/               虚构评测数据：冒烟 200 条、全量 600 条、P0 护栏 25 条
evals/baseline.json           回归基线与容差（EVAL-034 判定输入）
evals/tools/gen_cases.py      数据生成脚本（固定内容，可复现）
evalkit/                      流水线实现：lint / pii_scan / run / gate / report / pr_comment / secret_scan / notify / timing
services/ai-eval/             被测 AI 服务的评测模式（mock 模型，行为由提示词驱动）
services/notify-stub/         站内通知接口桩（收通知并落盘）
services/eval-runner/         评测执行器镜像（在 compose 内网调用被测服务）
docker-compose.yml            评测模式编排：服务只在内部网络互通，不映射宿主机端口
docs/runner-setup.md          自托管 runner 部署说明（安装、注册、标签、docker 权限、缓存目录）
docs/integration.md           与外部工单/系统的对接点（EVAL-034、模型网关、检索、站内通知）
docs/checks/                  运行取证明细（分支保护响应、评论存档、密钥扫描、耗时、AC 状态）
docs/screenshots/             运行记录与分支保护截图
tests/test_evalkit.py         流水线自测（抽样确定性、判定、扫描规则、报告标记）
```

## 触发与套件

| 触发 | 条件 | 套件 | 说明 |
| --- | --- | --- | --- |
| `pull_request` | 改动 `prompts/**`、`services/ai-eval/**`、`evals/**`、`evalkit/**`、`docker-compose.yml`、工作流自身 | `smoke` | 每工具固定种子抽 10 条 + 全部 P0；预算 20 分钟 |
| `schedule` | `0 18 * * *`（UTC）= 每天 02:00 Asia/Shanghai | `full` | 全量 600 + 25 条 P0 |
| `workflow_dispatch` | 手动，输入 `suite` / `tools` / `note` | 指定 | 可只跑某个工具 |

`concurrency.group` 按 PR 号聚合，`cancel-in-progress` 仅在 PR 事件为真：同一 PR 有新提交时取消旧运行，夜间与手动互不影响。

## 步骤序列

`eval-lint` → `eval-pii-scan` → `docker compose` 起被测服务（评测模式）→ `eval-run` → `eval-gate`（护栏 + 回归判定）
→ `eval-report` → 上传 HTML 报告构件（保留 30 天）→ PR 内发布/更新 Markdown 摘要评论；
其中 `eval-gate` 失败会让 job 失败，从而让 required check 失败；报告、构件、评论仍会执行（`if: always()`）。

旁路补充步骤：`流水线自测`（单元测试）、`冒烟耗时上限核对`（超 1200 秒即失败）、`密钥明文自查`（命中即失败）、
`nightly 失败通知`（仅 schedule 或手动 full 失败时触发）。

## 运行方法

```bash
# 1) 流水线依赖（宿主侧只用到 PyYAML）
python -m pip install -r requirements.txt

# 2) 本地跑一遍评测模式（需要 Docker 与 compose v2）
docker compose up -d --build ai-eval notify-stub
docker compose run --rm --no-deps eval-runner python -m evalkit.wait_health --url http://ai-eval:8080/healthz
docker compose run --rm eval-runner python -m evalkit.run --suite smoke --out artifacts/results.jsonl --meta artifacts/run-meta.json

# 3) 判定与报告
python -m evalkit.gate --results artifacts/results.jsonl --baseline evals/baseline.json --out artifacts/gate.json
python -m evalkit.report --run-url <本次运行地址> --artifact eval-report

# 4) 清理
docker compose down -v
```

预期输出：`eval-run` 打印 `suite=smoke cases=75 passed=75 failed=0`；`eval-gate` 打印 `decision=pass` 并写 `artifacts/gate.json`；
`eval-report` 写 `artifacts/report.html` 与 `artifacts/comment.md`。

## 测试方法

```bash
python -m unittest discover -s tests -v
```

15 个用例覆盖：冒烟抽样的确定性（两次抽样完全一致）、每工具 10 条、P0 全含、断言求值、P0 失败判负、
回归跌幅判定、提示词与数据集静态检查、密钥形态与密钥值泄露识别、个人信息规则与白名单、评论隐藏标记。

## 验收对照与证据

| 验收项 | 做法 | 证据 |
| --- | --- | --- |
| 1 改坏提示词的 PR 冒烟失败、无法合并 | 分支 `feature/relax-refusal` 把 `resource_match` 的 `refusal_policy` 由 `refuse` 改成 `none`，静态检查仍通过，冒烟在 `eval-gate` 判负；分支保护把 `eval` 设为必需状态检查（管理员同样受约束） | `docs/checks/branch-protection.json`、`docs/checks/merge-block.json`（合并尝试返回 405 Required status check "eval" is failing）、`docs/checks/run-records.json`、`docs/checks/gate-log.txt`、`docs/screenshots/ac1-pr2-checks.png`、`docs/screenshots/ac1-run-gate-failed.png` |
| 2 同一 PR 推两次只有 1 条评论且已更新 | 评论正文带隐藏标记 `<!-- eval-report-comment -->`，先按标记找到已有评论再 PATCH，不新增；两次运行后拉 `issues/{n}/comments` 存档 | `docs/checks/pr-comments.json`（PR #1 两次运行、PR #4 两次运行均只有 1 条评论且 updated_at 变化）、`docs/checks/run-records.json`、`docs/screenshots/ac2-pr1-single-comment.png`、`docs/screenshots/ac2-pr4-single-comment.png`（PR #4 两次推送后仍只有一条，正文显示真实触发方式） |
| 3 日志无密钥明文 | 流水线内 `evalkit.secret_scan`（形态 + 真实密钥值比对 + 正样本自测）；另把整份 Actions 日志导出，用真实密钥值逐字比对再做形态正则二次扫描 | `docs/checks/secret-scan.log`、`docs/checks/log-secret-scan.txt`（132448 字符、命中 0） |
| 4 冒烟总耗时 ≤ 20 分钟 | 流水线内按预算 1200 秒强制核对；另从 run 的 job 起止时间核算 | `docs/checks/timing.txt`（实测 25 到 46 秒）、`docs/checks/run-records.json` |

夜间全量与手动触发：`workflow_dispatch` 选 `full` 在坏分支上跑出失败，站内通知接口桩收到 POST 返回 202，载荷见 `docs/checks/notify-step.log`。

`docs/checks/ac-states.log` 按时间顺序记录每条 AC 的运行号、评论 id、合并响应与证据文件，便于逐字核对。

### 关键运行记录

| 运行 | 场景 | 结论 |
| --- | --- | --- |
| [46679328038](https://github.com/liaoyuqing/clawhunt-2062-eval-ci/actions/runs/46679328038) | PR #1 第二次推送，冒烟通过 | success |
| [46681806114](https://github.com/liaoyuqing/clawhunt-2062-eval-ci/actions/runs/46681806114) | 同一 PR 快速连推，旧运行被取消 | cancelled |
| [46684792880](https://github.com/liaoyuqing/clawhunt-2062-eval-ci/actions/runs/46684792880) | 坏提示词 PR，eval-gate 判负 | failure |
| [46687800149](https://github.com/liaoyuqing/clawhunt-2062-eval-ci/actions/runs/46687800149) | PR #4 第二次推送，评论按标记更新 | success |
| [46685015411](https://github.com/liaoyuqing/clawhunt-2062-eval-ci/actions/runs/46685015411) | 手动 full，失败后触发站内通知桩 | failure |

## 自托管 runner

客户环境把 `runs-on: ubuntu-latest` 改成 `runs-on: [self-hosted, linux, x64, eval]` 即可，其余不需要改：
评测数据、提示词、被测服务都在 runner 所在网络内，模型地址与密钥仍从仓库 secrets 注入。
安装、注册、标签、docker 权限与缓存目录见 `docs/runner-setup.md`。

## 对接点

- **EVAL-034（回归判定）**：`evalkit/gate.py` 的 `judge()` 已实现基线比对与容差判定，接口与数据契约见 `docs/integration.md`。
- **模型网关**：`services/ai-eval/app.py` 的 `compose_reply()` 是评测模式实现，正式环境替换为对客户模型网关的调用。
- **知识库检索**：`load_facts()` 是检索桩，正式环境换成知识库检索接口。
- **站内通知**：`evalkit/notify.py` 默认指向接口桩，正式环境改成站内通知服务地址。

## 数据与保密

仓库内全部为虚构测试数据：企业统一称「会员企业 A」「会员企业 B」，不含任何真实个人信息或企业信息；
交付物不出现客户名称。模型地址与密钥不进仓库、不进日志、不进报告。

## 已知边界

- 运行记录取自 GitHub 托管 `ubuntu-latest`，不是客户的自托管 runner；自托管侧只做了配置说明，未在客户内网实测。
- 被测 AI 服务是评测模式的 mock，行为由提示词 `behavior` 段驱动，用于验证流水线本身；真实模型质量需要在客户环境接网关后重新取基线。
- 评测数据的检索层是桩（按用例 id 返回既定事实），正式环境需接知识库检索。
