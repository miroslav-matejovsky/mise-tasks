"""Unit tests for tasks/common Python tasks."""

import contextlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
COMMON_DIR = REPO_ROOT / "tasks" / "common"


def load_task(module_name: str, path: Path):
    """Load a file task as a named Python module without executing __main__."""
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


clean = load_task("mise_common_clean", COMMON_DIR / "clean.py")
dev_overview = load_task("mise_common_dev", COMMON_DIR / "dev.py")
doctor = load_task("mise_common_doctor", COMMON_DIR / "doctor.py")
gcpr = load_task("mise_common_gcpr", COMMON_DIR / "gcpr.py")
release = load_task("mise_common_release", COMMON_DIR / "release.py")


class CleanTests(unittest.TestCase):
    def test_project_root_prefers_mise_project_root(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"MISE_PROJECT_ROOT": directory}, clear=False):
                self.assertEqual(clean.project_root(), Path(directory))
        with patch.dict(os.environ, {"MISE_PROJECT_ROOT": ""}, clear=False):
            self.assertEqual(clean.project_root(), Path.cwd())

    def test_removes_artifacts_and_preserves_sources_and_tools(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            removed = [
                "bin/app", ".cache/item", ".test-results/unit.log",
                "site/index.html", "cmd/app.exe",
            ]
            kept = ["cmd/main.go", ".venv/tool.exe", "vendor/tool.exe", ".git/tool.exe"]
            for name in removed + kept:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("keep or remove", encoding="utf-8")
            clean.clean(root)
            for name in removed:
                self.assertFalse((root / name).exists(), name)
            for name in kept:
                self.assertTrue((root / name).exists(), name)
            clean.clean(root)

    def test_does_not_follow_artifact_directory_links(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            root = Path(directory)
            target = Path(outside)
            (target / "keep.exe").touch()
            try:
                (root / "bin").symlink_to(target, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"directory symlinks unavailable: {error}")
            clean.clean(root)
            self.assertTrue((target / "keep.exe").exists())


class DoctorTests(unittest.TestCase):
    def test_prints_template_notice_and_exits_zero(self):
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(doctor.diagnose(), 0)
        output = stdout.getvalue().lower()
        self.assertIn("template", output)
        self.assertIn("no checks", output)


class ReleaseTests(unittest.TestCase):
    def test_validates_semver_before_running_commands(self):
        with patch("mise_common_release.subprocess.run") as run:
            for version in ["", "1.2", "01.2.3", "1.2.3-01", "1.2.3-a..b"]:
                with self.subTest(version=version), self.assertRaises(ValueError):
                    release.release(version)
            run.assert_not_called()

    def release_commands(self, version, overrides=None):
        responses = {
            ("git", "rev-parse", "--abbrev-ref", "HEAD"): "main",
            ("git", "status", "--porcelain"): "",
            ("git", "remote", "get-url", "--push", "origin"):
                "https://github.com/example/project.git",
            ("git", "rev-parse", "HEAD"): "abc123",
            ("git", "rev-parse", "origin/main"): "abc123",
        }
        responses.update(overrides or {})
        self.commands = []

        def run(args, **kwargs):
            self.commands.append(args)
            value = responses.get(tuple(args), "")
            if isinstance(value, Exception):
                raise value
            return subprocess.CompletedProcess(args, 0, value)

        with patch("mise_common_release.subprocess.run", side_effect=run), contextlib.redirect_stdout(io.StringIO()):
            release.release(version)
        return self.commands

    def test_release_normalizes_version_and_marks_prereleases(self):
        for version, prerelease in [("1.2.3", False), ("v1.2.3-rc.1+build.2", True)]:
            with self.subTest(version=version):
                commands = self.release_commands(version)
                tag = version if version.startswith("v") else f"v{version}"
                self.assertIn(
                    ["git", "tag", "-a", tag, "-m", f"Release {tag}"], commands,
                )
                self.assertIn(["git", "push", "origin", tag, "--quiet"], commands)
                self.assertEqual("--prerelease" in commands[-1], prerelease)

    def test_preconditions_prevent_tagging(self):
        cases = [
            {("git", "rev-parse", "--abbrev-ref", "HEAD"): "feature"},
            {("git", "status", "--porcelain"): " M README.md"},
            {("gh", "auth", "status"): FileNotFoundError("gh")},
            {("gh", "auth", "status"): subprocess.CalledProcessError(1, "gh")},
            {("git", "rev-parse", "origin/main"): "other"},
            {("git", "tag", "--list", "v1.2.3"): "v1.2.3"},
            {("git", "ls-remote", "--tags", "origin", "refs/tags/v1.2.3"): "abc refs/tags/v1.2.3"},
        ]
        for overrides in cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                    self.release_commands("1.2.3", overrides)
                for command in self.commands:
                    self.assertNotEqual(command[:3], ["git", "tag", "-a"])
                    self.assertNotEqual(command[:2], ["git", "push"])
                    self.assertNotEqual(command[:3], ["gh", "release", "create"])

    def test_failed_push_prevents_publishing(self):
        command = ("git", "push", "origin", "v1.2.3", "--quiet")
        with self.assertRaises(subprocess.CalledProcessError):
            self.release_commands(
                "1.2.3", {command: subprocess.CalledProcessError(1, command)},
            )
        self.assertFalse(any(args[:3] == ["gh", "release", "create"] for args in self.commands))

    def test_failed_publish_reports_already_pushed_tag(self):
        command = (
            "gh", "release", "create", "v1.2.3", "--repo",
            "https://github.com/example/project.git", "--verify-tag",
            "--title", "v1.2.3", "--generate-notes",
        )
        with self.assertRaisesRegex(RuntimeError, "tag v1.2.3 was pushed"):
            self.release_commands("1.2.3", {command: subprocess.CalledProcessError(1, command)})


class GcprTests(unittest.TestCase):
    def gcpr_commands(self, overrides=None):
        responses = {
            ("git", "rev-parse", "--abbrev-ref", "HEAD"): "mirmat-wip",
            ("git", "status", "--porcelain"): "",
            ("git", "ls-remote", "--heads", "origin", "refs/heads/mirmat-wip"): "",
        }
        responses.update(overrides or {})
        self.commands = []

        def run(args, **kwargs):
            self.commands.append(args)
            value = responses.get(tuple(args), "")
            if isinstance(value, Exception):
                raise value
            return subprocess.CompletedProcess(args, 0, value)

        with patch("mise_common_gcpr.subprocess.run", side_effect=run), contextlib.redirect_stdout(io.StringIO()):
            gcpr.close_pull_request()
        return self.commands

    def test_recreates_branch_from_latest_main(self):
        commands = self.gcpr_commands()
        self.assertEqual(commands[-5:], [
            ["git", "switch", "main"],
            ["git", "pull", "--ff-only"],
            ["git", "branch", "-D", "mirmat-wip"],
            ["git", "switch", "-c", "mirmat-wip"],
            ["git", "push", "-u", "origin", "mirmat-wip"],
        ])

    def test_preconditions_prevent_branch_changes(self):
        cases = [
            ({("git", "rev-parse", "--abbrev-ref", "HEAD"): "main"}, "must be on mirmat-wip"),
            ({("git", "status", "--porcelain"): " M README.md"}, "uncommitted changes"),
            (
                {("git", "ls-remote", "--heads", "origin", "refs/heads/mirmat-wip"):
                    "abc123\trefs/heads/mirmat-wip"},
                "still exists on origin",
            ),
        ]
        for overrides, message in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    self.gcpr_commands(overrides)
                for command in self.commands:
                    self.assertNotIn(command[1], ["switch", "pull", "branch", "push"])

    def test_failed_pull_keeps_local_branch(self):
        command = ("git", "pull", "--ff-only")
        with self.assertRaises(subprocess.CalledProcessError):
            self.gcpr_commands({command: subprocess.CalledProcessError(1, command)})
        self.assertNotIn(["git", "branch", "-D", "mirmat-wip"], self.commands)


class DevOverviewTests(unittest.TestCase):
    def make_dev(self, root):
        dev_dir = root / "dev"
        for category in dev_overview.CATEGORIES:
            category_dir = dev_dir / category
            category_dir.mkdir(parents=True)
            (category_dir / "README.md").write_text(f"# {category.title()}\n", encoding="utf-8")
        return dev_dir

    def test_empty_categories_show_zero_in_summary_and_none_in_detailed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_dev(root)
            reports = dev_overview.scan_dev(root)
            summary = dev_overview.format_overview(reports)
            self.assertIn("dev overview (summary)", summary)
            for category in dev_overview.CATEGORIES:
                self.assertRegex(summary, rf"{category}\s+0\b")
            detailed = dev_overview.format_overview(reports, detailed=True)
            self.assertIn("dev overview (detailed)", detailed)
            for category in dev_overview.CATEGORIES:
                self.assertIn(f"{category} (0)\n  (none)", detailed)

    def test_scans_all_categories_and_ignores_readme_and_hidden_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dev_dir = self.make_dev(root)

            plan_dir = dev_dir / "plans" / "auth-migration"
            plan_dir.mkdir()
            (plan_dir / "README.md").write_text("# Auth Migration\n", encoding="utf-8")
            (plan_dir / "01-contracts.md").write_text("# Step 1\n", encoding="utf-8")
            (plan_dir / "02-handlers.md").write_text("# Step 2\n", encoding="utf-8")
            (plan_dir / "progress.md").write_text("# Progress\n", encoding="utf-8")
            (dev_dir / "plans" / ".hidden-dir").mkdir()

            study_a = dev_dir / "studies" / "cache-options"
            study_a.mkdir()
            (study_a / "README.md").write_text("# Cache Options\n", encoding="utf-8")
            (study_a / "open-questions.md").write_text("- Which TTL?\n", encoding="utf-8")
            study_b = dev_dir / "studies" / "storage-layout"
            study_b.mkdir()
            (study_b / "README.md").write_text("# Storage Layout\n", encoding="utf-8")

            (dev_dir / "issues" / "crash-on-empty.md").write_text(
                '---\nstatus: "Observed"\nkind: "Regression"\n'
                'complexity: "medium"\nseverity: "major"\n---\n\n'
                "# Crash on Empty Input\n",
                encoding="utf-8",
            )
            (dev_dir / "issues" / ".DS_Store").write_text("noise", encoding="utf-8")

            (dev_dir / "backlog" / "add-metrics.md").write_text(
                '---\nvalue: "High"\neffort: "M"\ncomplexity: "easy"\n---\n\n'
                "# Add Metrics\n",
                encoding="utf-8",
            )

            (dev_dir / "principles" / "evidence.md").write_text(
                "# Evidence Before Assumption\n", encoding="utf-8",
            )

            reports = dev_overview.scan_dev(root)
            summary = dev_overview.format_overview(reports)
            self.assertIn("auth-migration", summary)
            self.assertIn("cache-options, storage-layout", summary)
            self.assertIn("crash-on-empty", summary)
            self.assertIn("add-metrics", summary)
            self.assertIn("evidence", summary)
            self.assertNotIn("README", summary)
            self.assertNotIn(".hidden-dir", summary)
            self.assertNotIn(".DS_Store", summary)

            detailed = dev_overview.format_overview(reports, detailed=True)
            self.assertIn("- auth-migration: Auth Migration (2 steps)", detailed)
            self.assertIn("- cache-options: Cache Options [open-questions.md]", detailed)
            self.assertIn("- storage-layout: Storage Layout", detailed)
            self.assertNotIn("Storage Layout [open-questions.md]", detailed)
            self.assertIn(
                "- crash-on-empty: Crash on Empty Input "
                "[severity=major, status=Observed, kind=Regression, complexity=medium]",
                detailed,
            )
            self.assertIn(
                "- add-metrics: Add Metrics [value=High, effort=M, complexity=easy]",
                detailed,
            )
            self.assertIn("- evidence: Evidence Before Assumption", detailed)

    def test_exceeding_limit_summarizes_instead_of_listing_items(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dev_dir = self.make_dev(root)
            values = ["Critical", "High", "High", "Medium", "Low", "Low"]
            for index, value in enumerate(values, start=1):
                (dev_dir / "backlog" / f"item-{index}.md").write_text(
                    f'---\nvalue: "{value}"\neffort: "S"\n---\n\n# Item {index}\n',
                    encoding="utf-8",
                )

            reports = dev_overview.scan_dev(root)
            summary = dev_overview.format_overview(reports, detailed=False, limit=5)
            self.assertIn("Critical: 1, High: 2, Medium: 1, Low: 2", summary)
            self.assertNotIn("item-1", summary)

            detailed_capped = dev_overview.format_overview(reports, detailed=True, limit=5)
            self.assertIn("backlog (6)", detailed_capped)
            self.assertIn("summarized (exceeds limit of 5)", detailed_capped)
            self.assertIn("Critical: 1, High: 2, Medium: 1, Low: 2", detailed_capped)
            self.assertNotIn("- item-1:", detailed_capped)

            detailed_unlimited = dev_overview.format_overview(reports, detailed=True, limit=0)
            for index in range(1, 7):
                self.assertIn(f"- item-{index}: Item {index}", detailed_unlimited)

    def test_exceeding_limit_summarizes_issues_and_studies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dev_dir = self.make_dev(root)
            for name, severity in [("a", "major"), ("b", "Major"), ("c", "minor")]:
                (dev_dir / "issues" / f"{name}.md").write_text(
                    f'---\nseverity: "{severity}"\n---\n\n# Issue {name}\n',
                    encoding="utf-8",
                )
            for name, has_questions in [("s1", True), ("s2", False), ("s3", True)]:
                study_dir = dev_dir / "studies" / name
                study_dir.mkdir()
                (study_dir / "README.md").write_text(f"# Study {name}\n", encoding="utf-8")
                if has_questions:
                    (study_dir / "open-questions.md").write_text("- Question?\n", encoding="utf-8")

            reports = dev_overview.scan_dev(root)
            summary = dev_overview.format_overview(reports, detailed=False, limit=2)
            self.assertIn("major: 2, minor: 1", summary)
            self.assertIn("2 with open-questions.md", summary)
            self.assertNotIn("s1", summary)

    def test_missing_dev_directory_raises_error(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                dev_overview.scan_dev(Path(directory))

    def test_missing_category_directory_reported_visibly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "dev" / "plans").mkdir(parents=True)
            reports = dev_overview.scan_dev(root)
            summary = dev_overview.format_overview(reports)
            self.assertRegex(summary, r"studies\s+missing")
            detailed = dev_overview.format_overview(reports, detailed=True)
            self.assertIn("studies (missing)", detailed)

    def test_cli_uses_mise_project_root_and_validates_flags(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dev_dir = self.make_dev(root)
            (dev_dir / "principles" / "evidence.md").write_text(
                "# Evidence Before Assumption\n", encoding="utf-8",
            )

            with patch.dict(os.environ, {"MISE_PROJECT_ROOT": str(root)}, clear=False):
                with contextlib.redirect_stdout(io.StringIO()) as stdout:
                    self.assertEqual(dev_overview.main([]), 0)
            self.assertIn("dev overview (summary)", stdout.getvalue())

            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(dev_overview.main(["--detailed"], root=root), 0)
            self.assertIn("dev overview (detailed)", stdout.getvalue())
            self.assertIn("- evidence: Evidence Before Assumption", stdout.getvalue())

            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(dev_overview.main(["-s"], root=root), 0)
            self.assertIn("dev overview (summary)", stdout.getvalue())

            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                dev_overview.main(["--limit", "-1"], root=root)
            self.assertNotEqual(error.exception.code, 0)

            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                dev_overview.main(["-s", "-d"], root=root)
            self.assertNotEqual(error.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
