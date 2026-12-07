# -*- coding: utf-8 -*-
"""اختبارات الفتح التلقائي لكروم في وكيل الجهاز — تعمل دون شبكة داخلية."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_agent():
    spec = importlib.util.spec_from_file_location("internal_agent", os.path.join(BASE, "agent", "internal_agent.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class EnsureChromeTests(unittest.TestCase):
    def setUp(self):
        self.agent = load_agent()
        self.cfg = dict(self.agent.DEFAULTS)

    def test_cdp_already_alive_no_launch(self):
        with mock.patch.object(self.agent, "check_cdp", return_value=(True, "Chrome/120")) as chk, \
             mock.patch.object(self.agent.subprocess, "Popen") as popen:
            ok, msg = self.agent.ensure_chrome(self.cfg)
        self.assertTrue(ok)
        popen.assert_not_called()

    def test_auto_open_launches_chrome_with_profile_and_port(self):
        launched = {}
        def fake_popen(args, creationflags=0):
            launched["args"] = args
            return mock.Mock()
        seq = [(False, "down"), (True, "Chrome/120")]
        with mock.patch.object(self.agent, "check_cdp", side_effect=seq), \
             mock.patch.object(self.agent, "find_chrome", return_value=r"C:\Chrome\chrome.exe"), \
             mock.patch.object(self.agent.subprocess, "Popen", side_effect=fake_popen), \
             mock.patch.object(self.agent, "chrome_profile_dir", return_value=r"C:\proj\chrome_profile"):
            ok, _ = self.agent.ensure_chrome(self.cfg)
        self.assertTrue(ok)
        args = launched["args"]
        self.assertIn("--remote-debugging-port=9222", args)
        self.assertIn("--user-data-dir=" + r"C:\proj\chrome_profile", args)
        self.assertTrue(any("login" in a for a in args))

    def test_missing_chrome_reports_clearly(self):
        with mock.patch.object(self.agent, "check_cdp", return_value=(False, "down")), \
             mock.patch.object(self.agent, "find_chrome", return_value=None):
            ok, msg = self.agent.start_chrome(self.cfg)
        self.assertFalse(ok)
        self.assertIn("chrome.exe", msg)

    def test_auto_open_disabled_respects_config(self):
        self.cfg["auto_open_chrome"] = False
        with mock.patch.object(self.agent, "check_cdp", return_value=(False, "down")), \
             mock.patch.object(self.agent.subprocess, "Popen") as popen:
            ok, _ = self.agent.ensure_chrome(self.cfg)
        self.assertFalse(ok)
        popen.assert_not_called()


class LoginRequiredTests(unittest.TestCase):
    def test_pull_marks_login_required_on_exit_2(self):
        agent = load_agent()
        cfg = dict(agent.DEFAULTS)
        with tempfile.TemporaryDirectory() as td:
            status = os.path.join(td, "agent_status.json")
            with mock.patch.object(agent, "STATUS_FILE", status), \
                 mock.patch.object(agent, "run_engine", side_effect=[(0, "ok"), (2, "login")]), \
                 mock.patch.object(agent, "publish_files", return_value=(True, "noop")), \
                 mock.patch.object(agent, "count_rows", return_value={}):
                r = agent.pull_all(cfg, ["bls", "ups"], "test")
            self.assertTrue(r["login_required"])
            self.assertFalse(r["ok"])
            st = json.load(open(status, encoding="utf-8"))
            self.assertEqual(st["last_pull_status"], "login_required")
            self.assertEqual(st["session"], "login_required")


if __name__ == "__main__":
    unittest.main()
