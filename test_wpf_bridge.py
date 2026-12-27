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
