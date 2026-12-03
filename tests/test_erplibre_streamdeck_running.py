#!/usr/bin/env python3
# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The running version record, running.py: its path under
$XDG_STATE_HOME, its JSON, its atomic replacement, and forget(), which
removes only the record of its own process. Every value is invented."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import streamdeck_stubs as S  # noqa: E402

S.install()
from erplibre_streamdeck import CONTRACT_VERSION, running  # noqa: E402

SHA = "0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c"


class RunningTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.clone = self.root / "clone"
        (self.clone / ".git" / "refs" / "heads").mkdir(parents=True)
        (self.clone / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
        (self.clone / ".git" / "refs" / "heads" / "main").write_text(
            SHA + "\n"
        )
        env = mock.patch.dict(
            os.environ, {"XDG_STATE_HOME": str(self.root / "state")}
        )
        env.start()
        self.addCleanup(env.stop)

    def test_the_file_lives_in_the_state_directory(self):
        self.assertEqual(
            self.root / "state" / "erplibre-home" / "deck_running.json",
            running.running_file(),
        )

    def test_record_writes_the_version_the_process_loaded(self):
        running.record(pid=4242, now=1700000000.5, deck_dir=self.clone)
        data = json.loads(running.running_file().read_text())
        self.assertEqual(
            {"format": 1, "contract": CONTRACT_VERSION, "commit": SHA,
             "pid": 4242, "started_at": 1700000000.5},
            data,
        )

    def test_a_clone_without_git_records_a_null_commit(self):
        running.record(pid=4242, now=1.0, deck_dir=self.root / "none")
        data = json.loads(running.running_file().read_text())
        self.assertIsNone(data["commit"])

    def test_a_new_start_replaces_the_record_without_leftovers(self):
        running.record(pid=4242, now=1.0, deck_dir=self.clone)
        running.record(pid=4242, now=2.0, deck_dir=self.clone)
        data = json.loads(running.running_file().read_text())
        self.assertEqual(2.0, data["started_at"])
        self.assertEqual(
            ["deck_running.json"],
            os.listdir(running.running_file().parent),
        )

    def test_forget_removes_only_its_own_record(self):
        running.record(pid=4242, now=1.0, deck_dir=self.clone)
        self.assertFalse(running.forget(pid=4343))
        self.assertTrue(running.running_file().exists())
        self.assertTrue(running.forget(pid=4242))
        self.assertFalse(running.running_file().exists())
        self.assertFalse(running.forget(pid=4242))

    def test_forget_leaves_an_unreadable_record(self):
        path = running.running_file()
        path.parent.mkdir(parents=True)
        path.write_text("{not json")
        self.assertFalse(running.forget(pid=4242))
        self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
