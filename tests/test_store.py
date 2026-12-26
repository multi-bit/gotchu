"""Local database tests. These tests never open a phone call."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from app.knowledge import load_agent_profile
from app.store import finish_call, get_profile, list_calls, save_profile, start_call, write_runtime_config


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        os.environ["GOTCHU_DATA_DIR"] = self._tmp.name
        os.environ.pop("AI_CALLER_DATA_DIR", None)
        os.environ.pop("AI_CALLER_CONFIG_DIR", None)
        os.environ.pop("GOTCHU_CONFIG_DIR", None)

    def tearDown(self) -> None:
        os.environ.pop("GOTCHU_DATA_DIR", None)
        os.environ.pop("AI_CALLER_DATA_DIR", None)
        os.environ.pop("AI_CALLER_CONFIG_DIR", None)
        os.environ.pop("GOTCHU_CONFIG_DIR", None)
        self._tmp.cleanup()

    def test_seeds_nextgen_profile_and_writes_runtime_config(self) -> None:
        profile = get_profile()
        self.assertEqual(profile.business_name, "NextGen Fitness Studio")
        self.assertIn("joining the gym", profile.greeting)
        folder = write_runtime_config()
        os.environ["GOTCHU_CONFIG_DIR"] = str(folder)
        loaded = load_agent_profile()
        self.assertEqual(loaded.business_name, "NextGen Fitness Studio")
        self.assertTrue(Path(loaded.knowledge_file).is_file())
        self.assertIn("1000 rupees", loaded.knowledge_text)

    def test_save_profile_and_call_history(self) -> None:
        saved = save_profile(
            "NextGen Fitness Studio",
            "Hi, I'm the AI assistant for NextGen Fitness Studio.",
            "# NextGen Fitness Studio\n\nMonthly plan: 1000 rupees per month\n",
        )
        self.assertEqual(saved.greeting, "Hi, I'm the AI assistant for NextGen Fitness Studio.")
        call_id = start_call("whatsapp")
        finish_call(call_id, "ended", "heard greeting")
        calls = list_calls()
        self.assertEqual(calls[0].id, call_id)
        self.assertEqual(calls[0].path, "whatsapp")
        self.assertEqual(calls[0].status, "ended")
        self.assertEqual(calls[0].note, "heard greeting")
