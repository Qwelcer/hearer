import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop import DesktopApi
from meeting import Meeting
from wpf_bridge import serve


class BridgeTest(unittest.TestCase):
    def test_settings_preserve_history_and_route_new_recordings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            default = root / "results"
            target = root / "Записи"
            target.mkdir()
            old_meeting = default / "meeting-20260101-120000-000000"
            old_meeting.mkdir(parents=True)
            (old_meeting / "transcript.txt").write_text("Старая встреча", encoding="utf-8")
            (root / "theme.txt").write_text("light", encoding="utf-8")

            with patch("desktop.RESULTS", default), patch("desktop.os.startfile") as open_folder:
                api = DesktopApi()
                output = io.StringIO()
                serve(api, [json.dumps(request) for request in [
                    ("poll", None), ("theme", "system"), ("folder", str(target)),
                    ("folder", str(target / "missing")), ("open", old_meeting.name),
                ]], output)
                initial, theme, folder, error, opened = map(json.loads, output.getvalue().splitlines())
                self.assertEqual(initial["theme"], "light")
                self.assertEqual(theme["theme"], "system")
                self.assertEqual(folder["folder"], str(target))
                self.assertEqual(folder["history"][0]["id"], old_meeting.name)
                self.assertIn("error", error)
                self.assertNotIn("error", opened)
                open_folder.assert_called_once_with(old_meeting)

                restarted = DesktopApi()
                self.assertEqual(restarted.theme(), "system")
                self.assertEqual(restarted.history()[0]["id"], old_meeting.name)
                with patch.object(Meeting, "start"):
                    restarted.start_stop()
                self.assertEqual(restarted._meeting.folder.parent, target)

    def test_controls(self):
        api = DesktopApi()
        output = io.StringIO()

        def requests():
            for cmd in ("poll", "record", "pause", "pause", "record"):
                yield json.dumps([cmd, None])
            self.assertTrue(api._meeting.stop.is_set())
            api._events.put(("capture_finished", None))
            yield '["poll", null]'
            api._events.put(("text", "[00:00:01] Участники · Проверка"))
            api._events.put(("recognition_finished", None))
            yield '["poll", null]'
            yield '["unknown", null]'

        with tempfile.TemporaryDirectory() as tmp, patch("desktop.RESULTS", Path(tmp)/"results"), \
                patch.object(Meeting, "start", lambda m: m.folder.mkdir(parents=True)):
            serve(api, requests(), output)
        idle, start, pause, resume, stop, process, done, error = map(json.loads, output.getvalue().splitlines())
        self.assertFalse(idle["recording"])
        self.assertTrue(start["recording"])
        self.assertTrue(pause["paused"])
        self.assertFalse(resume["paused"])
        self.assertTrue(stop["stopping"])
        self.assertTrue(process["processing"] and not process["recording"])
        self.assertFalse(done["processing"])
        self.assertEqual(done["history"][0]["timeline"], [{"start": 1, "text": "Проверка"}])
        self.assertIn("error", error)

    def test_eof_during_recording(self):
        api = DesktopApi()

        def finish(_):
            self.assertTrue(api._meeting.stop.is_set())
            for kind in ("capture_finished", "recognition_finished"):
                api._events.put((kind, None))

        with tempfile.TemporaryDirectory() as tmp, patch("desktop.RESULTS", Path(tmp)/"results"), \
                patch.object(Meeting, "start"), patch("wpf_bridge.time.sleep", finish):
            serve(api, ['["record",null]'], io.StringIO())
        self.assertFalse(api.snapshot()["processing"])
