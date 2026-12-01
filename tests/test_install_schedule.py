import fcntl
import os
import plistlib
import subprocess
import tempfile
import unittest
from pathlib import Path


INSTALLER = Path(__file__).resolve().parents[1] / "install.sh"


class SchedulerInstallTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        bin_dir = root / "bin"
        bin_dir.mkdir()
        self.home = root / "test & home"
        self.dest = root / "install % directory"
        self.config = self.home / "config dir"
        self.plist = self.home / "Library/LaunchAgents/com.fixture.update-all-clis.plist"
        self.env = {
            "HOME": str(self.home), "USER": "fixture",
            "PATH": os.pathsep.join((str(bin_dir), os.environ["PATH"])),
            "XDG_CONFIG_HOME": str(self.config), "PLATFORM": "Darwin",
            "CALLS": str(root / "calls"), "LOADED": str(root / "loaded"),
        }
        for name, body in {
            "uname": 'echo "$PLATFORM"',
            "launchctl": """
echo "$*" >> "$CALLS"
case "$1" in
    print) test -f "$LOADED" ;;
    enable) exit 0 ;;
    bootstrap)
        if test -e "$LOADED.fail"; then rm "$LOADED.fail"; exit 1; fi
        touch "$LOADED" ;;
    bootout) rm "$LOADED" ;;
    *) exit 2 ;;
esac
""",
            "systemctl": 'echo "$*" >> "$CALLS"\ntest "$2" != "${FAIL_COMMAND:-}"',
        }.items():
            exe = bin_dir / name
            exe.write_text("#!/bin/sh\n" + body)
            exe.chmod(0o755)

    def install(self, flag="--launchd", choice=""):
        return subprocess.run(
            ["bash", str(INSTALLER), "--dir", str(self.dest), flag],
            input=choice, text=True, capture_output=True, env=self.env,
        )

    def test_each_launchd_schedule_uses_the_manager_path(self):
        for choice, calendar, interval in (
            ("1", {"Hour": 8, "Minute": 0}, None),
            ("2", None, 21600),
            ("3", None, 43200),
            ("4", {"Weekday": 0, "Hour": 8, "Minute": 0}, None),
        ):
            with self.subTest(choice=choice):
                result = self.install(choice=choice + "\n")
                self.assertEqual(result.returncode, 0, result.stderr)
                job = plistlib.loads(self.plist.read_bytes())
                self.assertEqual(job["EnvironmentVariables"]["PATH"], self.env["PATH"])
                self.assertEqual(job.get("StartCalendarInterval"), calendar)
                self.assertEqual(job.get("StartInterval"), interval)
                self.assertEqual(job["RunAtLoad"], interval is not None)

    def test_launchd_reinstall_preserves_cadence_path_and_custom_environment(self):
        first = self.install(choice="4\n")
        self.assertEqual(first.returncode, 0, first.stderr)
        job = plistlib.loads(self.plist.read_bytes())
        self.assertEqual(job["StartCalendarInterval"], {"Weekday": 0, "Hour": 8, "Minute": 0})
        self.assertEqual(job["ProgramArguments"], [str(self.dest / "update_all_clis.sh")])
        env = job["EnvironmentVariables"]
        self.assertEqual(env["XDG_CONFIG_HOME"], str(self.config))
        self.assertEqual(env["UPDATE_ALL_CLIS_SUMMARY_FILE"], str(self.config / "update-all-clis/last-run-summary.txt"))
        env["PATH"] = "/custom/manager/bin:/usr/bin:/bin"
        env["CUSTOM"] = "required"
        self.plist.write_bytes(plistlib.dumps(job))
        again = self.install()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(plistlib.loads(self.plist.read_bytes()), job)

    def test_failed_bootstrap_restores_loaded_agent_and_reports_failure(self):
        first = self.install()
        self.assertEqual(first.returncode, 0, first.stderr)
        original = self.plist.read_bytes()
        Path(self.env["LOADED"] + ".fail").touch()
        failed = self.install(choice="2\n")
        self.assertNotEqual(failed.returncode, 0)
        self.assertNotIn("installed and loaded", failed.stdout)
        self.assertEqual(self.plist.read_bytes(), original)
        self.assertTrue(Path(self.env["LOADED"]).exists())

    def test_installer_defers_while_an_update_owns_the_lock(self):
        lock_dir = self.config / "update-all-clis/locks"
        lock_dir.mkdir(parents=True)
        with (lock_dir / "run.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            blocked = self.install()
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("update is in progress", blocked.stderr)
        self.assertFalse((self.dest / "update_all_clis.sh").exists())
        self.assertFalse(self.plist.exists())

    def test_systemd_requires_enabled_active_timer_and_quotes_install_path(self):
        self.env["PLATFORM"] = "Linux"
        self.env["FAIL_COMMAND"] = "is-active"
        failed = self.install("--systemd")
        self.assertNotEqual(failed.returncode, 0)
        self.assertNotIn("timer installed", failed.stdout)
        self.env.pop("FAIL_COMMAND")
        installed = self.install("--systemd")
        self.assertEqual(installed.returncode, 0, installed.stderr)
        service = (self.config / "systemd/user/update-all-clis.service").read_text()
        command = str(self.dest / "update_all_clis.sh").replace("%", "%%")
        self.assertIn(f'ExecStart="{command}"', service)
        self.assertIn(f'Environment="XDG_CONFIG_HOME={self.config}"', service)
        timer = (self.config / "systemd/user/update-all-clis.timer").read_text()
        self.assertIn("Persistent=true", timer)
