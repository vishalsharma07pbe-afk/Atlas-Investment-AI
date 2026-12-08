import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from app import ai_budgets

class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=patch.object(ai_budgets,"DB_PATH",Path(self.tmp.name)/"budgets.sqlite3")
        self.path.start()
    def tearDown(self):
        self.path.stop()
        self.tmp.cleanup()
    def test_minute_limit_and_new_minute(self):
        now=datetime(2026,11,14,8,0,tzinfo=timezone.utc)
        with patch.dict("os.environ",{"ATLAS_GEMINI_RPM":"2","ATLAS_GEMINI_RPD":"3"},clear=False):
            self.assertTrue(ai_budgets.reserve("GEMINI",now))
            self.assertTrue(ai_budgets.reserve("GEMINI",now))
            self.assertFalse(ai_budgets.reserve("GEMINI",now))
            self.assertTrue(ai_budgets.reserve("GEMINI",now+timedelta(minutes=1)))
            self.assertFalse(ai_budgets.reserve("GEMINI",now+timedelta(minutes=2)))
            self.assertTrue(ai_budgets.reserve("GEMINI",now+timedelta(days=1)))
    def test_disabled_paid_by_default(self):
        with patch.dict("os.environ",{"ATLAS_OPENAI_RPM":"0","ATLAS_OPENAI_RPD":"0"},clear=False):
            self.assertFalse(ai_budgets.reserve("OPENAI"))
    def test_invalid_config(self):
        with patch.dict("os.environ",{"ATLAS_GROQ_RPM":"unlimited"},clear=False):
            with self.assertRaisesRegex(ValueError,"INVALID_AI_BUDGET"):
                ai_budgets.reserve("GROQ")
    def test_usage(self):
        now=datetime(2026,11,14,8,0,tzinfo=timezone.utc)
        self.assertTrue(ai_budgets.reserve("OLLAMA",now))
        self.assertEqual(ai_budgets.usage("OLLAMA",now)["day_used"],1)
    def test_background_headroom_is_atomic_and_preserves_daily_cap(self):
        now=datetime(2026,11,14,8,0,tzinfo=timezone.utc)
        with patch.dict("os.environ",{"ATLAS_CHATGPT_PLAN_RPM":"1","ATLAS_CHATGPT_PLAN_RPD":"3"},clear=False):
            self.assertTrue(ai_budgets.reserve("CHATGPT_PLAN",now,daily_headroom=2))
            self.assertFalse(ai_budgets.reserve("CHATGPT_PLAN",now+timedelta(minutes=1),daily_headroom=2))
            self.assertTrue(ai_budgets.reserve("CHATGPT_PLAN",now+timedelta(minutes=1),daily_headroom=1))
            self.assertTrue(ai_budgets.reserve("CHATGPT_PLAN",now+timedelta(minutes=2)))
            self.assertFalse(ai_budgets.reserve("CHATGPT_PLAN",now+timedelta(minutes=3)))
    def test_transport_cooldown_persists_and_does_not_charge_or_block_other_provider(self):
        now=datetime(2026,11,14,8,0,tzinfo=timezone.utc)
        self.assertTrue(ai_budgets.defer("GEMINI","RATE_LIMITED",now))
        self.assertFalse(ai_budgets.reserve("GEMINI",now+timedelta(seconds=30)))
        self.assertEqual(ai_budgets.usage("GEMINI",now+timedelta(seconds=30))["day_used"],0)
        self.assertEqual(ai_budgets.usage("GEMINI",now+timedelta(seconds=30))["cooldown_reason"],"RATE_LIMITED")
        self.assertTrue(ai_budgets.reserve("GROQ",now+timedelta(seconds=30)))
        self.assertTrue(ai_budgets.reserve("GEMINI",now+timedelta(seconds=60)))
        self.assertFalse(ai_budgets.defer("GEMINI","AUTHENTICATION_FAILED",now))
    def test_provider_retry_after_extends_bounded_cooldown(self):
        now=datetime(2026,11,14,8,0,tzinfo=timezone.utc)
        self.assertTrue(ai_budgets.defer("GROQ","RATE_LIMITED",now,retry_after_seconds=900))
        self.assertFalse(ai_budgets.reserve("GROQ",now+timedelta(minutes=14)))
        self.assertTrue(ai_budgets.reserve("GROQ",now+timedelta(minutes=15)))
        with self.assertRaisesRegex(ValueError,"INVALID_PROVIDER_RETRY_AFTER"):
            ai_budgets.defer("GROQ","RATE_LIMITED",now,retry_after_seconds=100000)
    def test_verified_inference_marker_is_model_specific_and_expires(self):
        now=datetime(2026,11,14,8,0,tzinfo=timezone.utc)
        ai_budgets.record_success("GEMINI","model-one",now)
        self.assertIsNotNone(ai_budgets.last_success("GEMINI","model-one",now+timedelta(days=1)))
        self.assertIsNone(ai_budgets.last_success("GEMINI","model-two",now+timedelta(days=1)))
        self.assertIsNone(ai_budgets.last_success("GEMINI","model-one",now+timedelta(days=31)))
if __name__=="__main__":
    unittest.main()
