import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from patchbay import ContextChunk, PatchbayHarness, PatchbayPlanner, RepositoryScanner
from patchbay.cli import main


class PatchbayPlannerTests(unittest.TestCase):
    def test_plans_a_small_relevant_patch(self) -> None:
        planner = PatchbayPlanner(token_budget=50)
        client = ContextChunk("client.py", "retry timeout client request", 20)
        test = ContextChunk("tests/test_client.py", "test retry timeout", 15)
        unrelated = ContextChunk("docs/sky.md", "weather lights and installations", 20)

        plan = planner.plan("Fix the retry timeout in the HTTP client", [client, test, unrelated])

        self.assertEqual(plan.strategy, "bandage")
        self.assertEqual(plan.selected_ids, ("client.py", "tests/test_client.py"))
        self.assertEqual(plan.excluded_ids, ("docs/sky.md",))
        self.assertEqual(plan.estimated_tokens, 35)

    def test_escalates_for_weak_or_cross_cutting_evidence(self) -> None:
        planner = PatchbayPlanner()

        weak = planner.plan("Implement the billing ledger", [ContextChunk("api.py", "HTTP route", 12)])
        broad = planner.plan("Refactor the whole architecture", [ContextChunk("app.py", "architecture", 12)])

        self.assertEqual(weak.strategy, "escalate")
        self.assertEqual(broad.strategy, "escalate")

    def test_does_not_treat_documentation_as_sufficient_repair_evidence(self) -> None:
        plan = PatchbayPlanner().plan(
            "Fix retry timeout", [ContextChunk("README.md", "retry timeout client", 12)]
        )

        self.assertEqual(plan.strategy, "escalate")
        self.assertIn("documentation", plan.rationale)

    def test_exact_cache_skips_the_second_model_call(self) -> None:
        calls: list[tuple[str, tuple[ContextChunk, ...]]] = []
        harness = PatchbayHarness(PatchbayPlanner())
        chunks = [ContextChunk("app.py", "retry timeout", 12)]

        def complete(task: str, selected: tuple[ContextChunk, ...]) -> str:
            calls.append((task, selected))
            return "patched"

        first = harness.run("Fix retry timeout", chunks, complete)
        second = harness.run("Fix retry timeout", chunks, complete)

        self.assertTrue(first.model_called)
        self.assertFalse(second.model_called)
        self.assertEqual(second.plan.strategy, "memoize")
        self.assertEqual(len(calls), 1)


class ScannerAndCliTests(unittest.TestCase):
    def test_scanner_ignores_venvs_and_reads_source(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "client.py").write_text("# retry timeout\ndef retry_timeout(): pass\n")
            (root / ".venv").mkdir()
            (root / ".venv" / "ignored.py").write_text("secret")

            chunks = RepositoryScanner(root).chunks()

        self.assertEqual(tuple(chunk.id for chunk in chunks), ("client.py",))

    def test_cli_emits_a_json_plan(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "client.py").write_text("# retry timeout\ndef retry_timeout(): pass\n")
            output: list[str] = []

            import builtins
            real_print = builtins.print
            try:
                builtins.print = lambda value: output.append(value)
                status = main(["plan", "--task", "Fix retry timeout", "--path", str(root)])
            finally:
                builtins.print = real_print

        self.assertEqual(status, 0)
        self.assertEqual(json.loads(output[0])["strategy"], "bandage")
