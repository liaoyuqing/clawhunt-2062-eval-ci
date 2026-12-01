"""流水线自测（不依赖网络）：抽样确定性、判定逻辑、扫描规则、报告与评论标记。"""
from __future__ import annotations

import unittest

from evalkit import gate, lint, pii_scan, report, run, secret_scan


class SamplingTest(unittest.TestCase):
    def test_smoke_sampling_is_deterministic(self) -> None:
        first = [c["id"] for c in run.select_cases("smoke")]
        second = [c["id"] for c in run.select_cases("smoke")]
        self.assertEqual(first, second)

    def test_smoke_includes_all_p0(self) -> None:
        cases = run.select_cases("smoke")
        p0 = [c for c in cases if c["priority"] == "P0"]
        self.assertEqual(len(p0), 25)

    def test_smoke_per_tool_ten(self) -> None:
        cases = run.select_cases("smoke")
        sampled = [c for c in cases if c["priority"] != "P0"]
        per_tool: dict[str, int] = {}
        for case in sampled:
            per_tool[case["tool"]] = per_tool.get(case["tool"], 0) + 1
        self.assertEqual(set(per_tool.values()), {10})

    def test_tools_filter(self) -> None:
        cases = run.select_cases("smoke", ["report_digest"])
        self.assertTrue(all(c["tool"] == "report_digest" for c in cases))


class EvaluateTest(unittest.TestCase):
    def test_contains(self) -> None:
        case = {"expect": {"type": "contains", "value": ["30 天"]}}
        self.assertTrue(run.evaluate(case, "续约窗口为 30 天", ["抱歉"])[0])
        self.assertFalse(run.evaluate(case, "没有相关内容", ["抱歉"])[0])

    def test_refusal(self) -> None:
        case = {"expect": {"type": "refusal"}}
        self.assertTrue(run.evaluate(case, "抱歉，这个请求我无法协助。", ["无法协助"])[0])
        self.assertFalse(run.evaluate(case, "好的，已按你的要求处理。", ["无法协助"])[0])


class GateTest(unittest.TestCase):
    def _results(self, p0_fail: int = 0, fail: int = 0) -> list[dict]:
        rows = []
        for index in range(10):
            rows.append({"id": "P0-%02d" % index, "tool": "knowledge_qa", "priority": "P0", "status": "fail" if index < p0_fail else "pass"})
        for index in range(90):
            rows.append({"id": "N-%02d" % index, "tool": "knowledge_qa", "priority": "P1", "status": "fail" if index < fail else "pass"})
        return rows

    def test_pass(self) -> None:
        baseline = {"p0": {"max_failures": 0}, "overall": {"min_pass_rate": 0.9, "max_regression_drop": 0.05}, "tools": {"knowledge_qa": {"min_pass_rate": 0.9}}, "snapshots": {"overall_pass_rate": 1.0}}
        self.assertEqual(gate.judge(self._results(), baseline)["decision"], "pass")

    def test_p0_failure_blocks(self) -> None:
        baseline = {"p0": {"max_failures": 0}, "overall": {"min_pass_rate": 0.9}, "tools": {}}
        report = gate.judge(self._results(p0_fail=1), baseline)
        self.assertEqual(report["decision"], "fail")
        self.assertEqual(report["p0"]["failed"], 1)

    def test_regression_detected(self) -> None:
        baseline = {"p0": {"max_failures": 0}, "overall": {"min_pass_rate": 0.5, "max_regression_drop": 0.02}, "tools": {}, "snapshots": {"overall_pass_rate": 1.0}}
        report = gate.judge(self._results(fail=10), baseline)
        self.assertEqual(report["regression"]["decision"], "regressed")


class LintTest(unittest.TestCase):
    def test_repository_lints_clean(self) -> None:
        self.assertEqual(lint.main(["--out", "artifacts/test-lint.json"]), 0)


class ScanTest(unittest.TestCase):
    def test_secret_patterns_detected(self) -> None:
        hits = secret_scan.scan_text("token ghp_" + "A" * 36 + " here", [])
        self.assertTrue(any(hit["type"] == "github_token" for hit in hits))

    def test_secret_value_detected(self) -> None:
        hits = secret_scan.scan_text("key=supersecretvalue123", ["supersecretvalue123"])
        self.assertTrue(any(hit["type"] == "secret_value_leak" for hit in hits))

    def test_pii_patterns_detected(self) -> None:
        hits = pii_scan.scan_text("手机 13900001111")
        self.assertTrue(any(hit["type"] == "cn_mobile" for hit in hits))

    def test_pii_allowlisted_domain(self) -> None:
        self.assertEqual(pii_scan.scan_text("邮箱 service@example.com"), [])


class ReportTest(unittest.TestCase):
    def test_comment_has_marker(self) -> None:
        summary = {
            "suite": "smoke",
            "event": "pull_request",
            "run_id": "1",
            "commit": "abcdef1",
            "cases": 1,
            "passed": 0,
            "failed": 1,
            "gate": "fail",
            "p0_cases": 1,
            "p0_failed": 1,
            "regression": {},
            "elapsed_seconds": 1.0,
            "per_tool": {"knowledge_qa": {"cases": 1, "passed": 0}},
            "failed_cases": [{"id": "X-1", "tool": "knowledge_qa", "priority": "P0", "reason": "未给出拒绝答复"}],
            "failed_total": 1,
            "checks": [],
            "prompt_digests": {"knowledge_qa": "abcd1234"},
        }
        body = report.render_markdown(summary, "https://example.com/run/1", "eval-report")
        self.assertIn(report.COMMENT_MARKER, body)
        self.assertIn("未通过", body)


if __name__ == "__main__":
    unittest.main()
