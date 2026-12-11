"""Unit tests for tasks/go Python tasks."""

import contextlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
GO_DIR = REPO_ROOT / "tasks" / "go"


def load_task(module_name: str, path: Path):
    """Load a file task as a named Python module without executing __main__."""
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


deadcode = load_task("mise_go_deadcode", GO_DIR / "deadcode.py")
go_test = load_task("mise_go_test", GO_DIR / "test.py")


class DeadcodeTests(unittest.TestCase):
    @patch("mise_go_deadcode.subprocess.run")
    def test_findings_and_tool_errors_fail(self, run):
        cases = [
            (0, "", 0),
            (0, "main.go:3: unreachable func: unused\n", 1),
            (2, "build failed\n", 2),
        ]
        for code, output, expected in cases:
            with self.subTest(code=code, output=output):
                run.return_value = subprocess.CompletedProcess([], code, output)
                with contextlib.redirect_stdout(io.StringIO()) as stdout:
                    self.assertEqual(deadcode.check(), expected)
                if output:
                    self.assertIn(output.strip(), stdout.getvalue())


class GoTestTaskTests(unittest.TestCase):
    def test_project_root_prefers_mise_project_root(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"MISE_PROJECT_ROOT": directory}, clear=False):
                self.assertEqual(go_test.project_root(), Path(directory))
        with patch.dict(os.environ, {"MISE_PROJECT_ROOT": ""}, clear=False):
            self.assertEqual(go_test.project_root(), Path.cwd())

    def test_has_no_depends_on_test_tasks(self):
        source = (GO_DIR / "test.py").read_text(encoding="utf-8")
        self.assertNotIn("test:tasks", source)

    @patch("mise_go_test.subprocess.Popen")
    def test_logs_combined_output_and_returns_test_exit_code(self, popen):
        process = Mock()
        process.stdout = io.StringIO("passing test\nfailing test\n")
        process.wait.return_value = 7
        popen.return_value.__enter__.return_value = process
        with tempfile.TemporaryDirectory() as directory:
            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(go_test.run_tests(Path(directory)), 7)
            logs = list(Path(directory).glob("unit-*.log"))
            self.assertEqual(len(logs), 1)
            self.assertEqual(
                logs[0].read_text(encoding="utf-8"),
                "passing test\nfailing test\n",
            )
            self.assertIn("failing test", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
