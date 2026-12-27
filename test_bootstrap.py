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
        setup.ensure_group(run, Mock(), notes.append, "CUDA", ("torch==2.8.0+cu128",), "import torch")
        self.assertEqual(run.call_count, 4)
        self.assertIn("--no-cache-dir", run.call_args_list[2].args)
        self.assertEqual(run.call_args_list[-1].args, (setup.PYTHON, "-c", "import torch"))
        self.assertTrue(any("2/3" in text for text in notes))
        sleep.assert_called_once_with(2)

    @patch("bootstrap.time.sleep")
    def test_persistent_failure_is_not_ignored(self, sleep):
        run = Mock(side_effect=subprocess.CalledProcessError(1, "pip"))
        with self.assertRaisesRegex(setup.SetupFailure, "CUDA"):
            setup.ensure_group(run, Mock(), Mock(), "CUDA", ("torch==2.8.0+cu128",), "import torch")
        self.assertEqual(run.call_count, 3)
        self.assertIn("--ignore-installed", run.call_args.args)
        self.assertNotIn("gigaam", str(run.call_args))
        self.assertEqual(sleep.call_count, 2)

    def test_repair_only_incomplete_wheel(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            info = root / "Lib/site-packages/pyaudiowpatch-0.2.12.9.dist-info"
            info.mkdir(parents=True)
            with patch.object(setup, "ENVIRONMENT", root):
                packages = ("numpy==2.*", "PyAudioWPatch==0.2.12.9")
                run = Mock()
                setup.ensure_group(run, Mock(), Mock(), "Audio", packages, "import pyaudiowpatch")
                repair = run.call_args_list[0].args
                self.assertIn("--ignore-installed", repair)
                self.assertIn("--no-deps", repair)
                self.assertIn(packages[1], repair)
                self.assertNotIn(packages[0], repair)
                (info / "RECORD").touch()
                self.assertEqual(list(setup.missing_records(packages)), [])

    def test_old_marker_does_not_hide_missing_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "packages-v1.txt"
            marker.write_text("cpu")
            ffmpeg = root / "ffmpeg.exe"
            ffmpeg.touch()
            with patch.multiple(setup, RUNTIME=root / "python.exe", FFMPEG=ffmpeg, DEPENDENCIES=marker,
                                environment_matches_runtime=lambda: True):
                for module in setup.MODULES:
                    folder = root / "Lib" / "site-packages" / module
                    folder.mkdir(parents=True)
                    (folder / "__init__.py").touch()
                self.assertTrue(setup.dependencies_ready())
                (root / "Lib/site-packages/gigaam/__init__.py").unlink()
                self.assertFalse(setup.dependencies_ready())

    def test_cpu_setup_does_not_call_pip_or_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "packages-060.txt"
            with patch.multiple(setup, USER_DATA=root, SETUP_LOG=root / "setup.log",
                                DEPENDENCIES=marker), patch("bootstrap.subprocess.Popen") as popen:
                proc = popen.return_value.__enter__.return_value
                proc.wait.return_value = 0
                setup.install_dependencies(False, Mock())
                self.assertEqual(marker.read_text().strip(), "cpu")
                commands = [call.args[0] for call in popen.call_args_list]
                self.assertEqual([cmd[0] for cmd in commands], [str(setup.RUNTIME), str(setup.FFMPEG)])
                self.assertNotIn("pip", commands[0])

    def test_existing_models_skip_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in setup.MODEL_FILES:
                (root / name).write_bytes(b"test")
            with patch.object(setup, "MODEL_DIR", root), patch("urllib.request.urlopen") as network:
                setup.prepare_models(Mock())
                network.assert_not_called()
