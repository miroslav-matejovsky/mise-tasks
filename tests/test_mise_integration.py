"""Contract and mise-loader integration tests for published task packs."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
TASKS_ROOT = REPO_ROOT / "tasks"
COMMON_DIR = TASKS_ROOT / "common"
GO_DIR = TASKS_ROOT / "go"

EXPECTED_COMMON_TASKS = {"clean", "default", "dev", "doctor", "gcpr", "release"}
EXPECTED_GO_TASKS = {
    "all", "arch-lint", "deadcode", "deps", "fmt", "lint", "run", "test", "tidy",
    "vendor", "vet",
}


class TaskContractTests(unittest.TestCase):
    def test_all_python_tasks_have_shebang_lf_description_and_executable_bit(self):
        scripts = sorted(TASKS_ROOT.rglob("*.py"))
        self.assertTrue(scripts, "expected Python task scripts under tasks/")
        for script in scripts:
            with self.subTest(script=script.relative_to(REPO_ROOT).as_posix()):
                raw = script.read_bytes()
                self.assertNotIn(b"\r", raw, "task script must use LF line endings")
                text = raw.decode("utf-8")
                lines = text.splitlines()
                self.assertTrue(lines and lines[0] == "#!/usr/bin/env python")
                self.assertTrue(
                    any(line.startswith("#MISE description=") for line in lines[:5]),
                    "missing #MISE description header",
                )
                if sys.platform != "win32":
                    self.assertTrue(
                        os.access(script, os.X_OK),
                        f"task script is not executable: {script}",
                    )

    def test_all_toml_files_parse_cleanly(self):
        toml_files = [REPO_ROOT / ".mise" / "config.toml", *sorted(TASKS_ROOT.rglob("*.toml"))]
        for path in toml_files:
            with self.subTest(path=path.relative_to(REPO_ROOT).as_posix()):
                with path.open("rb") as handle:
                    data = tomllib.load(handle)
                self.assertIsInstance(data, dict)


@unittest.skipUnless(shutil.which("mise"), "mise executable is not on PATH")
class MiseLoaderIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.bin_dir = self.base / "bin"
        self.bin_dir.mkdir()
        # Ensure `#!/usr/bin/env python` resolves to the active test interpreter even
        # when mise has not installed Python into this isolated test environment.
        python_shim = self.bin_dir / ("python.exe" if sys.platform == "win32" else "python")
        if sys.platform == "win32":
            shutil.copy2(sys.executable, python_shim)
        else:
            python_shim.symlink_to(sys.executable)

        self.env = os.environ.copy()
        self.env.update({
            "MISE_CACHE_DIR": str(self.base / "cache"),
            "MISE_DATA_DIR": str(self.base / "data"),
            "MISE_CONFIG_DIR": str(self.base / "config"),
            "MISE_STATE_DIR": str(self.base / "state"),
            "MISE_YES": "1",
            "MISE_TRUSTED_CONFIG_PATHS": f"{self.base}{os.pathsep}{REPO_ROOT}",
            "PATH": f"{self.bin_dir}{os.pathsep}{self.env.get('PATH', '')}",
        })

    def tearDown(self):
        self.temp_dir.cleanup()

    def run_mise(self, args: list[str], cwd: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["mise", *args], cwd=cwd, env=self.env, text=True, capture_output=True,
        )

    def write_consumer_config(self, consumer: Path, extra_toml: str = "") -> None:
        config_dir = consumer / ".mise"
        config_dir.mkdir(parents=True, exist_ok=True)
        common_path = COMMON_DIR.as_posix()
        go_path = GO_DIR.as_posix()
        (config_dir / "config.toml").write_text(
            "[task_config]\n"
            "includes = [\n"
            f'  "{common_path}",\n'
            f'  "{go_path}",\n'
            "]\n"
            f"{extra_toml}",
            encoding="utf-8",
        )

    def test_consumer_discovers_all_common_and_go_tasks(self):
        consumer = self.base / "consumer"
        self.write_consumer_config(consumer)
        result = self.run_mise(["tasks", "ls", "--no-header"], consumer)
        self.assertEqual(result.returncode, 0, result.stderr)
        names = {line.split()[0] for line in result.stdout.splitlines() if line.strip()}
        self.assertEqual(names, EXPECTED_COMMON_TASKS | EXPECTED_GO_TASKS)

    def test_remote_clean_from_subdirectory_cleans_consumer_root(self):
        consumer = self.base / "consumer"
        self.write_consumer_config(consumer)
        subdir = consumer / "pkg" / "sub"
        subdir.mkdir(parents=True)
        artifact = consumer / ".test-results" / "old.log"
        artifact.parent.mkdir(parents=True)
        artifact.write_text("stale", encoding="utf-8")

        result = self.run_mise(["run", "clean"], subdir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(artifact.exists())
        self.assertTrue((COMMON_DIR / "clean.py").exists())

    def test_remote_doctor_prints_template_notice(self):
        consumer = self.base / "consumer"
        self.write_consumer_config(consumer)
        result = self.run_mise(["run", "doctor"], consumer)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("template", result.stdout.lower())

    def test_remote_dev_scans_consumer_dev_from_subdirectory(self):
        consumer = self.base / "consumer"
        self.write_consumer_config(consumer)
        subdir = consumer / "internal" / "app"
        subdir.mkdir(parents=True)
        (consumer / "dev" / "principles").mkdir(parents=True)
        (consumer / "dev" / "principles" / "clarity.md").write_text(
            "# Clarity First\n", encoding="utf-8",
        )

        result = self.run_mise(["run", "dev", "--detailed"], subdir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("- clarity: Clarity First", result.stdout)

    def test_inline_override_wins_over_included_task(self):
        consumer = self.base / "consumer"
        self.write_consumer_config(
            consumer,
            '\n[tasks.fmt]\ndescription = "Local fmt override"\nrun = "echo local-fmt-ok"\n',
        )
        result = self.run_mise(["run", "fmt"], consumer)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("local-fmt-ok", result.stdout)

    def test_repo_config_loads_common_and_local_tasks_with_repo_project_root(self):
        # Verify exact task set when checked out under a non-reserved folder name.
        checkout = self.base / "shared-mise-tasks"
        shutil.copytree(REPO_ROOT / ".mise", checkout / ".mise")
        shutil.copytree(TASKS_ROOT, checkout / "tasks")
        result = self.run_mise(["tasks", "ls", "--no-header"], checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        names = {line.split()[0] for line in result.stdout.splitlines() if line.strip()}
        self.assertEqual(names, EXPECTED_COMMON_TASKS | {"test", "all"})

        # Verify `clean` resolves its execution dir to REPO_ROOT (never its parent
        # directory) even when this checkout directory is named `mise-tasks`.
        info = self.run_mise(["tasks", "info", "clean", "--json"], REPO_ROOT)
        self.assertEqual(info.returncode, 0, info.stderr)
        task_info = json.loads(info.stdout)
        self.assertEqual(Path(task_info["dir"]).resolve(), REPO_ROOT.resolve())
        root_tasks = self.run_mise(["tasks", "ls", "--no-header"], REPO_ROOT)
        self.assertEqual(root_tasks.returncode, 0, root_tasks.stderr)
        root_names = {line.split()[0] for line in root_tasks.stdout.splitlines() if line.strip()}
        self.assertTrue((EXPECTED_COMMON_TASKS | {"test", "all"}).issubset(root_names))


if __name__ == "__main__":
    unittest.main()
