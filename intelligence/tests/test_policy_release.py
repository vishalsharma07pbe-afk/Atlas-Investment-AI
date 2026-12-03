from base64 import b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json
import sqlite3

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app import decision_quality, performance_protection, policy_release as release, stock_shadow_policy as shadow


class PolicyReleaseTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.instant = datetime(2026, 12, 2, 5, tzinfo=timezone.utc)
        self.declaration = self.instant - timedelta(days=350)
        self.private = Ed25519PrivateKey.generate()
        public = self.private.public_key().public_bytes_raw()
        (self.directory / "policy-review-public-key.bin").write_bytes(public)
        self.enterContext(patch.object(release, "_pin", return_value=sha256(public).hexdigest()))
        self.entitlement = self.enterContext(patch.object(release, "_permitted", return_value=True))
        self.report = {"research_date": self.instant.date().isoformat(), "status": "RESEARCH_AVAILABLE",
                       "scan_status": {"stocks": {"state": "WATCHES_AVAILABLE"}},
                       "performance_protection": {"methodology": performance_protection.VERSION,
                                                  "status": "NO_OBSERVED_HOLD", "qualified": False, "held_scopes": []},
                       "decision_quality": {"methodology": decision_quality.VERSION, "qualified": False},
                       "market_context": {"status": "OBSERVED_BENCHMARK_REGIME", "trend": "RISING",
                                          "as_of": (self.instant.date()-timedelta(days=1)).isoformat(),
                                          "volatility_regime": "BELOW_HIGH_THRESHOLD"}}
        self.mature = [{"day": (self.declaration.date()+timedelta(days=68*i+1)).isoformat(),
                        "fingerprint": release.fingerprint(i), "all_outcomes_verified": True} for i in range(5)]
        # Declare criteria before prospective publications, without loading review artifacts or attempting promotion.
        old_report = {**self.report, "research_date": self.declaration.date().isoformat()}
        release.refresh(shadow.VERSION, old_report, self.connect, self.declaration, self.declaration.date(),
                        self.baskets, directory=self.directory)

    def connect(self):
        db = sqlite3.connect(self.directory / "state.db")
        db.row_factory = sqlite3.Row
        return db

    def baskets(self, _db, day, declared):
        self.assertEqual(declared, self.declaration)
        return self.mature if day == self.instant.date() else []

    def row(self, instant=None, report=None):
        with self.connect() as db:
            return release.status(db, shadow.VERSION, self.instant.date(), self.baskets, directory=self.directory,
                                  instant=instant or self.instant+timedelta(hours=1), report=report)

    def refresh(self, ordinal, report=None):
        instant = self.instant+timedelta(minutes=ordinal)
        release.refresh(shadow.VERSION, report or self.report, self.connect, instant, instant.date(), self.baskets,
                        directory=self.directory)

    def control(self, action, number, **extra):
        body = {"schema": release.VERSION, "policy": shadow.VERSION, "criteria_sha256": release.fingerprint(release.CRITERIA),
                "sequence": number, "command": action, "issued_at": self.instant.isoformat(),
                "expires_at": (self.instant+timedelta(days=20)).isoformat(), **extra}
        signed = self.private.sign(release.canonical(body))
        (self.directory / "policy-release.json").write_text(json.dumps({"payload": body, "signature": b64encode(signed).decode()}))
        return body

    def evidence(self, *, wrong_historical=False, wrong_basket=False):
        shared = {"policy": shadow.VERSION, "source_sha256": "a"*64, "independent_source_sha256": "b"*64,
                  "authorization_verified": True, "benchmark": "NIFTY 50 TRI", "stress_bps_per_side": 60}
        historical = {**shared, "schema": "INDEPENDENT-STOCK-POLICY-HISTORY-1", "start": "2019-01-01",
                      "held_out_start": "2024-01-01", "end": "2026-09-30", "full_policy_replay_verified": True,
                      "point_in_time_eligibility_verified": True, "costs_taxes_liquidity_verified": True,
                      "matched_adverse_windows": 3, "held_out_max_drawdown_percent": -15,
                      "held_out_stress_excess_vs_cash_pp": 10, "held_out_stress_excess_vs_tri_pp": -2 if wrong_historical else 5,
                      "held_out_stress_excess_vs_equal_weight_pp": 4}
        forward = {**shared, "schema": "INDEPENDENT-STOCK-POLICY-PROSPECTIVE-1", "net_after_costs_taxes_verified": True,
                   "baskets": [{"day": b["day"], "fingerprint": "c"*64 if wrong_basket else b["fingerprint"],
                                "stress_excess_vs_tri_pp": 2, "drawdown_percent": -8} for b in self.mature]}
        def save(name, document):
            filename = f"policy-evidence-{name}.json"
            data = release.canonical(document)
            (self.directory / filename).write_bytes(data)
            return {"file": filename, "sha256": sha256(data).hexdigest()}
        return {"historical_evidence": save("history", historical), "prospective_evidence": save("forward", forward),
                "prospective_observed_through": self.instant.date().isoformat()}

    def test_promotion_adverse_suspension_and_reviewed_rollback(self):
        self.assertEqual(self.row()["state"], "SHADOW_ONLY")
        self.control("REVIEW", 1)
        self.refresh(1)
        self.assertEqual(self.row()["state"], "PROMOTION_REVIEW")
        prior = self.control("APPROVE", 2, **self.evidence())
        self.refresh(2)
        accepted = self.row()
        self.assertEqual((accepted["state"], accepted["qualified"]), ("APPROVED", False))
        adverse = {**self.report, "market_context": {**self.report["market_context"], "trend": "FALLING",
                                                     "volatility_regime": "HIGH_HISTORICAL_VOLATILITY"}}
        self.assertEqual(self.row(report=adverse)["reason"], "ADVERSE_MARKET_REGIME")
        self.refresh(3, report=adverse)
        self.refresh(4)  # An expired hold cannot be cleared by replaying the old request.
        self.assertEqual(self.row()["state"], "SUSPENDED")
        self.control("ROLLBACK", 3, target_review_sha256=release.fingerprint(prior))
        self.refresh(5)
        self.assertEqual(self.row()["state"], "ROLLBACK")
        self.entitlement.return_value = False
        self.assertEqual(self.row()["state"], "SUSPENDED")
        self.refresh(6)
        self.entitlement.return_value = True
        self.control("RETIRE", 4)
        self.refresh(7)
        self.control("APPROVE", 5, **self.evidence())
        self.refresh(8)
        self.assertEqual(self.row()["state"], "RETIRED")
        shadow_state = shadow.summary(self.connect, self.instant.date())
        self.assertEqual(shadow_state["release"], "RETIRED")
        self.assertEqual(shadow.proposal({}, {**self.report, "stock_shadow_study": shadow_state}, self.instant.date())["reason"],
                         "POLICY_RETIRED")
        with self.connect() as db:
            self.assertEqual([r[0] for r in db.execute("SELECT state FROM stock_policy_release_events ORDER BY id")],
                             ["SHADOW_ONLY", "PROMOTION_REVIEW", "APPROVED", "SUSPENDED", "ROLLBACK", "SUSPENDED", "RETIRED"])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM stock_policy_release_events")

    def test_rejects_unmatched_history_immature_rows_and_changed_bytes(self):
        self.control("APPROVE", 1, **self.evidence())
        self.refresh(1)
        self.assertEqual(self.row()["state"], "PROMOTION_REVIEW")
        self.control("APPROVE", 2, **self.evidence(wrong_historical=True))
        self.refresh(2)
        self.assertEqual(self.row()["state"], "PROMOTION_REVIEW")
        self.control("APPROVE", 3, **self.evidence(wrong_basket=True))
        self.refresh(3)
        self.assertEqual(self.row()["state"], "PROMOTION_REVIEW")
        self.mature[0]["all_outcomes_verified"] = False
        self.control("APPROVE", 4, **self.evidence())
        self.refresh(4)
        self.assertEqual(self.row()["state"], "PROMOTION_REVIEW")
        self.mature[0]["all_outcomes_verified"] = True
        self.control("APPROVE", 5, **self.evidence())
        self.refresh(5)
        self.assertEqual(self.row()["state"], "APPROVED")
        (self.directory / "policy-evidence-forward.json").write_text("{}")
        self.assertEqual(self.row()["state"], "SUSPENDED")

    def test_wrong_signature_and_unknown_rollback_are_fail_closed(self):
        self.control("REVIEW", 1)
        envelope = self.directory / "policy-release.json"
        changed = json.loads(envelope.read_text())
        changed["payload"]["command"] = "APPROVE"
        envelope.write_text(json.dumps(changed))
        self.refresh(1)
        self.assertEqual(self.row()["state"], "SHADOW_ONLY")
        self.control("ROLLBACK", 2, target_review_sha256="a"*64)
        self.refresh(2)
        self.assertEqual(self.row()["reason"], "ROLLBACK_TARGET_NOT_CURRENTLY_APPROVED")

    def test_completed_no_action_stays_healthy_without_releasing_a_persisted_hold(self):
        self.control("REVIEW", 1)
        self.refresh(1)
        self.control("APPROVE", 2, **self.evidence())
        self.refresh(2)
        empty = {**self.report, "status": "NO_SUPPORTED_CANDIDATES", "decision_quality": {}, "performance_protection": {},
                 "scan_status": {"stocks": {"state": "COMPLETED_NO_MATCHES"}}}
        self.refresh(3, report=empty)
        self.assertEqual(self.row(report=empty)["state"], "APPROVED")
        with self.connect() as db:
            performance_protection._table(db)
            db.execute("INSERT INTO allocation_protection_state VALUES (?,?,?,?)",
                       (performance_protection.VERSION, "EARNINGS", "ADVERSE", self.instant.isoformat()))
        self.assertEqual(self.row(report=empty)["reason"], "PERFORMANCE_OR_FORECAST_HOLD")
        self.refresh(4, report=empty)
        self.assertEqual(self.row()["state"], "SUSPENDED")
