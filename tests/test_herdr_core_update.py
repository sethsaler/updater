import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import update_herdr_core as herdr


class HerdrCoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        target = home / ".local/share/herdr-core/active/Herdr Core.app/Contents/MacOS/herdr-core"
        target.parent.mkdir(parents=True)
        target.touch()
        self.binary = home / ".local/bin/herdr-core"
        self.binary.parent.mkdir(parents=True)
        self.binary.symlink_to(target)
        for mock in (patch.object(Path, "home", return_value=home),
                     patch.object(herdr.shutil, "which", return_value=str(self.binary)),
                     patch.object(herdr.sys, "platform", "darwin"),
                     patch.dict(os.environ, {}, clear=True)):
            mock.start()
            self.addCleanup(mock.stop)

    @staticmethod
    def download(url, dest):
        if url.endswith(".json"):
            dest.write_text('{"version": "0.1.23"}')
        else:
            dest.touch()

    def test_current_bundle_only_checks_manifest(self):
        with patch.object(herdr, "installed_version", return_value=(0, 1, 23)), \
                patch.object(herdr, "download", side_effect=self.download) as download:
            self.assertEqual(herdr.update(), 0)
            self.assertEqual(download.call_count, 1)

    def test_install_is_pinned_and_verified_at_active_launcher(self):
        with patch.object(herdr, "installed_version", side_effect=[(0, 1, 21), (0, 1, 23)]) as version, \
                patch.object(herdr, "download", side_effect=self.download), \
                patch.object(herdr.subprocess, "run") as run:
            self.assertEqual(herdr.update(), 0)
            self.assertEqual(run.call_args.kwargs["env"]["HC_VERSION"], "0.1.23")
            self.assertEqual(version.call_args.args, (self.binary,))

    def test_zero_exit_with_old_bundle_fails(self):
        with patch.object(herdr, "installed_version", return_value=(0, 1, 21)), \
                patch.object(herdr, "download", side_effect=self.download), \
                patch.object(herdr.subprocess, "run"), self.assertRaisesRegex(ValueError, "active"):
            herdr.update()

    def test_other_installation_uses_native_command(self):
        self.binary.unlink()
        self.binary.touch()
        with patch.object(herdr.subprocess, "call", return_value=7) as native, \
                patch.object(herdr, "download") as download:
            self.assertEqual(herdr.update(), 7)
            self.assertEqual(native.call_args.args[0], [self.binary, "update"])
            download.assert_not_called()
