# 取证明细索引

本目录保存验收所需的原始记录，全部来自真实运行，未做手工修改。

| 文件 | 覆盖的验收项 | 内容 |
| --- | --- | --- |
| `branch-protection.json` | AC1 | 分支保护接口原始响应：必需状态检查为 `eval`、strict 开启、管理员同样受约束 |
| `merge-block.json` | AC1 | PR #2 的 mergeable_state、合并尝试返回 405 Required status check "eval" is failing、check run 结论 |
| `run-records.json` | AC1/AC2/AC4 | 7 条关键运行的 jobs、步骤、起止时间，用于核算耗时与定位失败步骤 |
| `gate-log.txt` | AC1 | 坏提示词那次运行里 eval-gate 步骤的日志原文：护栏失败 5 条、总通过率 0.9333、resource_match 0.6667、跌幅 0.0667 |
| `pr-comments.json` | AC2 | PR #1 至 PR #4 的评论存档：每个 PR 只有 1 条，含 created_at 与 updated_at 对比 |
| `secret-scan.log` | AC3 | 流水线内密钥扫描步骤输出：findings=0 |
| `log-secret-scan.txt` | AC3 | 整份运行日志（132448 字符）的扫描方式、真实密钥值比对与形态正则命中数 |
| `notify-step.log` | 夜间通知 | 全量失败后通知接口桩的返回：202 与载荷 |
| `timing.txt` | AC4 | 按 job 起止时间核算的冒烟耗时（25 到 46 秒）与 1200 秒预算 |
| `ac-states.log` | 全部 | 按时间顺序的验收状态，含运行号、评论 id、合并响应、证据文件名 |

截图在 `docs/screenshots/`：

- `ac1-pr2-checks.png` 与 `ac1-pr2-checks-alt.png`：PR #2 的检查页，`eval` 为失败（alt 版本带失败时长 29 秒与注释入口）。
- `ac1-run-gate-failed.png`：失败运行页，Status Failure、总时长 34 秒、构件 eval-report-46684792880-smoke。
- `ac2-pr1-single-comment.png`：PR #1 合并页，只有一条机器人评论。该评论产生于运行标识透传修复之前，正文里的触发方式显示为 local，属已修复的历史现象。
- `ac2-pr4-single-comment.png`：PR #4 两次推送后的对话页，仍然只有一条机器人评论，正文已显示真实的 `触发 pull_request，提交 9d0c197`。
- `ac2-pr4-checks-passed.png`：PR #4 检查页，`eval` 通过。
- `ac4-actions-runs.png`：运行列表。
