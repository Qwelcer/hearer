import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import bootstrap as setup


class DependencyTest(unittest.TestCase):
    @patch("bootstrap.time.sleep")
    def test_pip_success_but_missing_import(self, sleep):
        run = Mock(side_effect=[None, subprocess.CalledProcessError(1, "import"), None, None])
        notes = []
        setup.ensure_group(run, Mock(), notes.append, "GigaAM", (setup.GIGAAM,), "import gigaam")
        self.assertEqual(run.call_count, 4)
        self.assertIn("--no-cache-dir", run.call_args_list[2].args)
        self.assertEqual(run.call_args_list[-1].args, (setup.PYTHON, "-c", "import gigaam"))
        self.assertTrue(any("2/3" in text for text in notes))
        sleep.assert_called_once_with(2)

    @patch("bootstrap.time.sleep")
    def test_persistent_failure_is_not_ignored(self, sleep):
        run = Mock(side_effect=subprocess.CalledProcessError(1, "pip"))
        with self.assertRaisesRegex(setup.SetupFailure, "GigaAM"):
            setup.ensure_group(run, Mock(), Mock(), "GigaAM", (setup.GIGAAM,), "import gigaam")
        self.assertEqual(run.call_count, 3)
        self.assertIn("--force-reinstall", run.call_args.args)
        self.assertNotIn("torch", str(run.call_args))
        self.assertEqual(sleep.call_count, 2)

    def test_old_marker_does_not_hide_missing_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "packages-v1.txt"
            marker.write_text("cpu")
            ffmpeg = root / "ffmpeg.exe"
            ffmpeg.touch()
            with patch.multiple(setup, ENVIRONMENT=root, FFMPEG=ffmpeg, DEPENDENCIES=marker,
                                environment_matches_runtime=lambda: True):
                for module in setup.MODULES:
                    folder = root / "Lib" / "site-packages" / module
                    folder.mkdir(parents=True)
                    (folder / "__init__.py").touch()
                self.assertTrue(setup.dependencies_ready())
                (root / "Lib/site-packages/gigaam/__init__.py").unlink()
                self.assertFalse(setup.dependencies_ready())
