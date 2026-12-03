import json
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from app import decision_quality, performance_protection, stock_shadow_policy as shadow
from tests.test_decision_quality import stock


class StockShadowTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'public.db'

        def connect():
            db = sqlite3.connect(path)
            db.row_factory = sqlite3.Row
            return db

        self.connect = connect
        self.instant = datetime(2026, 11, 28, 6, tzinfo=timezone.utc)
        self.day = self.instant.date()
        self.row = stock()
        self.row.update(id=1, exchange="NSE", symbol="TEST", horizon="ELITE",
                        filing_context={"status": "CORROBORATED_REPORTED_QUARTER", "period": "2026-09-30"})
        self.row["growth_outlook"]["observed_quarter"] = "2026-09-30"
        self.report = {"methodology": "INVESTMENT-ANALYST-1", "research_date": self.day.isoformat(),
                       "status": "RESEARCH_AVAILABLE", "stocks": [self.row], "funds": []}
        decision_quality.attach(self.report, self.day)
        performance_protection.attach(self.report, connect)

    def test_positive_hold_cancel_and_expiry_are_shadow_only(self):
        def state():
            decision = shadow.proposal(self.row, self.report, self.day)
            self.assertFalse(decision['qualified'])
            self.assertEqual(decision['release'], 'SHADOW_ONLY')
            return decision['state']

        self.assertEqual(state(), 'SHADOW_ENTRY')
        self.report['performance_protection']['held_scopes'] = ['EARNINGS']
        self.assertEqual(state(), 'HOLD')
        self.report['performance_protection']['held_scopes'] = []
        self.row['valuation_scenario']['scenarios'][0]['upside_downside_percent'] = -10
        self.assertEqual(state(), 'HOLD')  # Cached quality contradicts revised evidence.
        decision_quality.attach(self.report, self.day)
        self.assertEqual(state(), 'CANCEL')
        self.day += timedelta(days=5)
        self.assertEqual(state(), 'EXPIRED')

    def test_publications_survive_revisions_with_one_outcome_per_day(self):
        self.assertEqual(shadow.publish(self.report, self.connect, self.instant), 1)
        self.assertEqual(shadow.publish(self.report, self.connect, self.instant), 0)
        self.row['allocation_evidence_hold'] = 'EVIDENCE_LOST'
        self.assertEqual(shadow.publish(self.report, self.connect, self.instant + timedelta(minutes=5)), 1)
        with self.connect() as db:
            versions = db.execute('SELECT evidence FROM stock_shadow_publications ORDER BY id').fetchall()
            self.assertEqual([json.loads(v[0])['policy']['state'] for v in versions], ['SHADOW_ENTRY', 'HOLD'])
            self.assertEqual(db.execute('SELECT count(*) FROM watch_outcomes').fetchone()[0], 1)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute('UPDATE stock_shadow_publications SET evidence=?', ('{}',))
        summary = shadow.summary(self.connect, self.day)
        self.assertEqual((summary['published'], summary['immature'], summary['revisions']), (1, 1, 1))
        unavailable = shadow.summary(self.connect, self.day + timedelta(days=80))
        self.assertEqual((unavailable['mature'], unavailable['unobservable'], unavailable['matched']), (1, 1, 0))
        self.assertIsNone(unavailable['mean_entry_net_price_index_excess_pp'])

    def test_job_publishes_to_the_actual_shadow_ledger(self):
        from app import autonomous_research as scheduler
        snapshot = {'enabled': True, 'scope': 'PUBLIC_MARKET_RESEARCH_ONLY', 'research_date': self.day.isoformat(),
                    'investment_analyst': self.report, 'sections': []}
        with patch.object(scheduler, 'now', return_value=self.instant), patch.object(scheduler, '_connect', self.connect), \
                patch.object(scheduler, 'read_overview', return_value=snapshot), \
                patch('app.multi_strategy_prospective.publish'), patch('app.ranking_challenger.publish'):
            self.assertEqual(scheduler._execute_job('MULTI_STRATEGY_PUBLICATION'), 'PASS_COMPLETED')
        self.assertEqual(shadow.summary(self.connect, self.day)['published'], 1)

    def test_nonoverlap_selection_cannot_skip_a_missing_first_basket(self):
        dates = {self.day + timedelta(days=n*68): [3, 2] for n in range(6)}
        dates[self.day] = [None, 5]
        dates[self.day + timedelta(days=1)] = [200]
        study = shadow.independent_review(dates)
        self.assertEqual((study['eligible_nonoverlapping_dates'], study['complete_dates']), (6, 5))
        self.assertEqual(study['mean_stress_excess_pp'], 2.5)
        self.assertEqual(study['status'], 'HISTORICAL_AND_TOTAL_RETURN_VALIDATION_REQUIRED')
        self.assertEqual(shadow.independent_review({d: [-1] for d in dates})['status'], 'ADVERSE_REVIEW')

    def test_release_basket_requires_a_post_declaration_publication_and_observed_cutoff(self):
        self.assertEqual(shadow.publish(self.report, self.connect, self.instant), 1)
        mature = self.day + timedelta(days=60)
        today = self.day + timedelta(days=74)
        outcome = {"evidence_version": shadow.watch_outcomes.OUTCOME_EVIDENCE_VERSION,
                   "calendar_status": "STORED_SESSIONS_MATCHED", "corporate_action_status": "NO_RECORDED_CROSSING_ACTION",
                   "observations": 41, "history_fingerprint": "c"*64, "entry_date": (self.day+timedelta(days=2)).isoformat(),
                   "exit_date": mature.isoformat(), "action_context_through": mature.isoformat(),
                   "entry_close": 100, "exit_close": 111, "source_code": "UPSTOX"}
        with self.connect() as db:
            immature = shadow.prospective_baskets(db, mature, self.instant)
            self.assertEqual(immature, [])
            db.execute("UPDATE watch_outcomes SET status='OBSERVED',outcome=?,attempted_at=?",
                       (json.dumps(outcome), (self.instant+timedelta(days=71)).isoformat()))
            inbox = shadow.prospective_baskets(db, today, self.instant)
            self.assertEqual(len(inbox), 1)
            self.assertTrue(inbox[0]['all_outcomes_verified'])
            self.assertEqual(shadow.prospective_baskets(db, today, self.instant+timedelta(seconds=1)), [])
            before_receipt = shadow.prospective_baskets(db, self.day+timedelta(days=70), self.instant)
            self.assertFalse(before_receipt[0]['all_outcomes_verified'])
            self.assertNotEqual(before_receipt[0]['fingerprint'], inbox[0]['fingerprint'])
