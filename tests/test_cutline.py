import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from cutline import ContextChunk, CutlineHarness, CutlinePlanner, JsonlTelemetry, RepositoryScanner, SQLiteCache
from cutline.cli import main
from cutline.benchmark import load_cases, run_cases
from cutline.evaluate import evaluate_history
from cutline.mcp import handle
from cutline.providers import _compile_prompt
from cutline.verify import run_verification


class PlannerTests(unittest.TestCase):
    def test_task_noise_and_camel_case_identifiers_do_not_hide_the_target(self) -> None:
        planner = CutlinePlanner(token_budget=50)
        target = ContextChunk("models.py::Response", "class Response:\n    reason: str", 20, path="models.py")
        unrelated = ContextChunk("docs.md", "Fix every broken thing", 20, path="docs.md", kind="documentation")

        plan = planner.plan("Fix Response.reason to str", [unrelated, target])

        self.assertEqual(plan.strategy, "bandage")
        self.assertEqual(plan.selected_ids, ("models.py::Response",))

    def test_escalates_when_only_generic_content_matches(self) -> None:
        plan = CutlinePlanner().plan(
            "Improve static typing imports", [ContextChunk("models.py::Parser", "typing imports", 12, path="models.py")]
        )

        self.assertEqual(plan.strategy, "escalate")
        self.assertIn("identifier", plan.rationale)

    def test_prefers_changed_evidence_when_relevance_is_equal(self) -> None:
        planner = CutlinePlanner(token_budget=20)
        stable = ContextChunk("client.py::retry", "retry timeout", 20, path="client.py")
        changed = ContextChunk("transport.py::retry", "retry timeout", 20, path="transport.py", changed=True)

        plan = planner.plan("Fix retry timeout", [stable, changed])

        self.assertEqual(plan.strategy, "bandage")
        self.assertEqual(plan.selected_ids, ("transport.py::retry",))

    def test_escalates_for_broad_scope_and_documentation_only_repair(self) -> None:
        planner = CutlinePlanner()
        broad = planner.plan("Refactor the whole architecture", [ContextChunk("app.py", "architecture", 12)])
        docs = planner.plan("Fix retry timeout", [ContextChunk("README.md", "retry timeout", 12, kind="documentation")])

        self.assertEqual(broad.strategy, "escalate")
        self.assertEqual(docs.strategy, "escalate")

    def test_exact_cache_skips_second_model_call(self) -> None:
        calls: list[str] = []
        harness = CutlineHarness(CutlinePlanner())
        chunks = [ContextChunk("app.py", "retry timeout", 12)]

        first = harness.run("Fix retry timeout", chunks, lambda *_: calls.append("called") or "patched")
        second = harness.run("Fix retry timeout", chunks, lambda *_: "should not run")

        self.assertTrue(first.model_called)
        self.assertFalse(second.model_called)
        self.assertTrue(second.cache_hit)
        self.assertEqual(len(calls), 1)


class RepositoryTests(unittest.TestCase):
    def test_scanner_extracts_python_symbols_and_skips_secrets(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "client.py").write_text("def retry_timeout():\n    return 1\n\nclass Client:\n    pass\n")
            (root / ".env").write_text("API_KEY=do-not-read")
            (root / "id_rsa").write_text("do-not-read")

            chunks = RepositoryScanner(root).chunks()

        self.assertEqual(tuple(chunk.id for chunk in chunks), ("client.py::retry_timeout", "client.py::Client"))
        self.assertEqual(chunks[0].start_line, 1)
        self.assertEqual(chunks[0].end_line, 2)

    def test_scanner_extracts_class_methods_as_budget_friendly_chunks(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "client.py").write_text("class Client:\n    def retry_timeout(self):\n        return 1\n")

            chunks = RepositoryScanner(root).chunks()

        self.assertEqual(tuple(chunk.id for chunk in chunks), ("client.py::Client", "client.py::Client.retry_timeout"))

    def test_scanner_extracts_top_level_type_aliases(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "types.py").write_text("JsonType: str = \"json\"\n")

            chunks = RepositoryScanner(root).chunks()

        self.assertEqual(tuple(chunk.id for chunk in chunks), ("types.py::JsonType",))

    def test_plan_cli_emits_receipt(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "client.py").write_text("def retry_timeout():\n    return 1\n")
            output: list[str] = []

            import builtins
            real_print = builtins.print
            try:
                builtins.print = lambda value: output.append(value)
                status = main(["plan", "--task", "Fix retry timeout", "--path", str(root)])
            finally:
                builtins.print = real_print

        payload = json.loads(output[0])
        self.assertEqual(status, 0)
        self.assertEqual(payload["strategy"], "bandage")
        self.assertEqual(payload["selected"][0]["id"], "client.py::retry_timeout")
        self.assertIn("token_savings_ratio", payload)

    def test_scanner_extracts_typescript_declarations(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "client.ts").write_text("export function retryTimeout() { return 1; }\nexport class Client {}\n")

            chunks = RepositoryScanner(root).chunks()

        self.assertEqual(tuple(chunk.id for chunk in chunks), ("client.ts::retryTimeout", "client.ts::Client"))

    def test_scanner_extracts_commonjs_property_exports(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "response.js").write_text("res.send = function send(body) { return body }\nexports.set = function set() {}\n")

            chunks = RepositoryScanner(root).chunks()

        self.assertEqual(tuple(chunk.id for chunk in chunks), ("response.js::res.send", "response.js::exports.set"))


class IntegrationTests(unittest.TestCase):
    def test_sqlite_cache_and_private_telemetry(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            cache = SQLiteCache(root / "cache.sqlite")
            telemetry_path = root / "events.jsonl"
            harness = CutlineHarness(CutlinePlanner(), cache=cache, telemetry=JsonlTelemetry(telemetry_path))
            chunks = [ContextChunk("app.py", "retry timeout", 12)]
            harness.run("Fix retry timeout SECRET_TASK", chunks, lambda *_: "patched SECRET_OUTPUT")
            cache.close()
            event = telemetry_path.read_text()

        self.assertIn('"model_called":true', event)
        self.assertNotIn("SECRET_TASK", event)
        self.assertNotIn("SECRET_OUTPUT", event)

    def test_mcp_returns_selected_text_and_rejects_escape(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "client.py").write_text("def retry_timeout():\n    return 1\n")
            request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "cutline_plan_context", "arguments": {"task": "Fix retry timeout"}}}
            response = handle(request, root)
            payload = json.loads(response["result"]["content"][0]["text"])
            escape = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "cutline_inspect_repository", "arguments": {"path": ".."}}}

            self.assertIn("text", payload["selected"][0])
            with self.assertRaises(ValueError):
                handle(escape, root)

    def test_compiled_provider_prompt_has_source_boundaries(self) -> None:
        prompt = _compile_prompt("Fix retry", [ContextChunk("client.py::retry", "def retry(): pass", 5, path="client.py", start_line=2, end_line=2)])

        self.assertIn('<evidence path="client.py:2-2">', prompt)
        self.assertIn("Fix retry", prompt)

    def test_benchmark_reports_baseline_and_planned_context(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / "repo"
            repo.mkdir()
            (repo / "client.py").write_text("def retry_timeout():\n    return 1\n")
            manifest = root / "cases.json"
            manifest.write_text(json.dumps([{"id": "retry", "task": "Fix retry timeout", "repository": "repo"}]))

            report = run_cases(load_cases(manifest), default_budget=100)

        self.assertEqual(report["case_count"], 1)
        self.assertEqual(report["cases"][0]["strategy"], "bandage")
        self.assertIn("baseline_input_tokens", report["cases"][0])

    def test_ci_command_writes_receipt_and_runs_safe_argv_test(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "client.py").write_text("def retry_timeout():\n    return 1\n")
            summary = root / "summary.md"
            output = root / "outputs.txt"

            status = main([
                "ci", "--task", "Fix retry timeout", "--path", str(root),
                "--summary-file", str(summary), "--github-output", str(output),
                "--test-command-json", '["python3", "-c", "print(1)"]',
            ])

            receipt = summary.read_text()
            step_outputs = output.read_text()
        self.assertEqual(status, 0)
        self.assertIn("Cutline context receipt", receipt)
        self.assertIn("verification_passed=true", step_outputs)

    def test_verification_times_out_without_a_shell(self) -> None:
        result = run_verification(["python3", "-c", "import time; time.sleep(1)"], timeout_seconds=0.01)

        self.assertTrue(result.timed_out)
        self.assertFalse(result.passed)

    def test_history_evaluation_scores_real_changed_file_retrieval(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
            (root / "client.py").write_text("def retry_timeout():\n    return 1\n")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "add client"], cwd=root, check=True)
            (root / "client.py").write_text("def retry_timeout():\n    return 2\n")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "Fix retry timeout"], cwd=root, check=True)

            report = evaluate_history(root, max_commits=2, token_budget=100)

        self.assertEqual(report["evaluated_cases"], 1)
        self.assertEqual(report["cases"][0]["changed_file_recall"], 1.0)
