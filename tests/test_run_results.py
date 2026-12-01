import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class RunResultsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.state = self.home / ".config/update-all-clis"
        self.state.mkdir(parents=True)
        self.config = self.home / "config.json"
        self.config.write_text(json.dumps({"known": {"fixture-tool": "true"}, "bulk": {}}))
        (self.state / "cache.json").write_text(json.dumps([{"name": "fixture-tool", "origin": "manual"}]))
        self.summary = self.home / "last-summary"
        self.env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / ".config"),
                        CONFIG_FILE=str(self.config), CONFIG_LOCAL_FILE=str(self.home / "local.json"),
                        UPDATE_ALL_CLIS_SELF_UPDATE="", UPDATE_ALL_CLIS_NOTIFY="0",
                        UPDATE_ALL_CLIS_HISTORY_FILE=str(self.state / "history.jsonl"),
                        UPDATE_ALL_CLIS_SUMMARY_FILE=str(self.summary), UAC_EXECUTOR="", SKIP="", HOLD="")

    def invoke(self, *args):
        return subprocess.run([str(ROOT / "update_all_clis.sh"), "--no-scan", "--no-precheck",
                               "--quiet", "--retries=0", *args], env=self.env,
                              capture_output=True, text=True, timeout=20)

    def override_library_command(self, name):
        shim = self.home / "shim.py"
        shim.write_text(
            "import os, sys\n"
            f"if sys.argv[1] == {name!r}: sys.exit(1)\n"
            f"os.execv(sys.executable, [sys.executable, {str(ROOT / 'lib_update_all_clis.py')!r}, *sys.argv[1:]])\n"
        )
        self.env["LIB_SCRIPT"] = str(shim)

    def test_incomplete_executor_results_and_crashes_fail_run(self):
        runner = self.home / "runner.py"
        self.env["TUI_SCRIPT"] = str(runner)
        for code in (0, 23):
            with self.subTest(code=code):
                runner.write_text(f"raise SystemExit({code})\n")
                run = self.invoke("--json-summary")
                self.assertEqual(run.returncode, code or 1, run.stderr)
                self.assertIn("0 results for 1 planned jobs", run.stderr)
                self.assertIn("incomplete", json.loads(run.stdout)["error"])
                self.assertIn("incomplete", self.summary.read_text())

    def test_failed_snapshot_preserves_job_history(self):
        self.override_library_command("snapshot-versions")
        run = self.invoke()
        self.assertEqual(run.returncode, 0, run.stderr)
        record = json.loads((self.state / "history.jsonl").read_text())
        self.assertEqual((record["name"], record["status"], record["version_after"]), ("fixture-tool", "ok", "?"))
        self.assertIn("1 ok", self.summary.read_text())

    def test_active_launcher_versions_refresh_history_and_cache(self):
        launcher = self.home / "fixture-tool"
        launcher.write_text('#!/bin/sh\ncat "$HOME/installed-version"\n')
        launcher.chmod(0o755)
        self.env["PATH"] = str(self.home) + os.pathsep + self.env["PATH"]
        version = self.home / "installed-version"
        version.write_text("fixture-tool 0.1.23\n")
        cache = self.state / "cache.json"
        cache.write_text(json.dumps([{"name": "fixture-tool", "origin": "manual",
                                      "version": "fixture-tool 0.1.21"}]))
        self.config.write_text(json.dumps({"known": {
            "fixture-tool": 'echo "fixture-tool 0.1.24" > "$HOME/installed-version"'
        }, "bulk": {}}))
        original_mtime = launcher.stat().st_mtime_ns
        run = self.invoke()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(launcher.stat().st_mtime_ns, original_mtime)
        record = json.loads((self.state / "history.jsonl").read_text())
        self.assertEqual((record["version_before"], record["version_after"]),
                         ("fixture-tool 0.1.23", "fixture-tool 0.1.24"))
        self.assertEqual(json.loads(cache.read_text())[0]["version"], "fixture-tool 0.1.24")

    def test_amp_release_age_does_not_report_a_version_change(self):
        launcher = self.home / "amp"
        launcher.write_text('#!/bin/sh\ncat "$HOME/amp-version"\n')
        launcher.chmod(0o755)
        self.env["PATH"] = str(self.home) + os.pathsep + self.env["PATH"]
        release = "0.0.1796140857-g919975 (released 2026-12-01T16:00:57.000Z"
        (self.home / "amp-version").write_text(release + ", 59m ago)\n")
        (self.state / "cache.json").write_text(json.dumps([{"name": "amp", "origin": "manual"}]))
        self.config.write_text(json.dumps({"known": {
            "amp": f'echo "{release}, 1h ago)" > "$HOME/amp-version"'
        }, "bulk": {}}))
        run = self.invoke()
        self.assertEqual(run.returncode, 0, run.stderr)
        record = json.loads((self.state / "history.jsonl").read_text())
        self.assertEqual(record["version_before"], release + ")")
        self.assertEqual(record["version_after"], record["version_before"])

    def test_history_write_failure_reaches_scheduler(self):
        (self.state / "history.jsonl").mkdir()
        run = self.invoke()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("Could not save update results", run.stderr)

    def test_discovery_error_uses_previous_inventory_but_fails_run(self):
        self.override_library_command("scan-dirs")
        run = self.invoke("--rescan", "--json-summary")
        self.assertEqual(run.returncode, 1, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report["ok"], 1)
        self.assertIn("previous inventory", report["error"])

    def test_summary_error_preserves_last_complete_file(self):
        self.summary.write_text("previous run\n")
        self.override_library_command("run-summary")
        run = self.invoke()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("Could not save update summary", run.stderr)
        self.assertEqual(self.summary.read_text(), "previous run\n")

    def test_failed_pipeline_is_a_failed_job_in_both_executors(self):
        self.config.write_text(json.dumps({"known": {"fixture-tool": "false | cat"}, "bulk": {}}))
        for executor in ("python", "bash"):
            with self.subTest(executor=executor):
                self.env["UAC_EXECUTOR"] = executor
                run = self.invoke("--parallel=1", "--json-summary")
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertEqual(json.loads(run.stdout), {"ok": 0, "failed": 1})

    def test_unverifiable_major_hold_stays_held(self):
        self.env["HOLD"] = "fixture-tool:major"
        for broken_resolver in (False, True):
            with self.subTest(broken_resolver=broken_resolver):
                if broken_resolver:
                    self.override_library_command("resolve-major-holds")
                run = self.invoke()
                self.assertEqual(run.returncode, 0, run.stderr)
                record = json.loads((self.state / "history.jsonl").read_text().splitlines()[-1])
                self.assertEqual((record["status"], record["cmd"]), ("held", "major:env:unknown"))
