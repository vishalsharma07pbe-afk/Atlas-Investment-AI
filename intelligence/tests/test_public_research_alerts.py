import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from app import public_research_alerts,notifications,economic_calendar

class ResearchAlertsTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime.now(timezone.utc)
        today=self.now.astimezone(public_research_alerts.IST).date()
        self.day=(today-timedelta(days=1)).isoformat()
        self.prior=(today-timedelta(days=2)).isoformat()
        row={"exchange":"NSE","id":1,"symbol":"TEST","isin":"INE009A01021","as_of":self.day}
        pressure={**row,"price_volume_pressure":{"status":"OBSERVED_PRICE_VOLUME_ONLY","as_of":self.day,
             "adjustment_status":"ADJUSTED","calendar_status":"LATEST_SESSION_MATCHED_ONLY","relative_volume":3,
             "change_percent":-4,"findings":["HIGH_VOLUME_DECLINE_REVIEW","HIGH_VOLUME_UPSIDE_REJECTION_REVIEW"]}}
        breakout={**row,"followthrough":{"status":"OBSERVED_FOLLOWTHROUGH","as_of":self.day,"adjustment_status":"ADJUSTED",
             "events":[{"direction":"UPSIDE","status":"REENTRY_OBSERVED","signal_date":self.prior,"reentry_date":self.day}]}}
        self.section={"section":"NSE","status":"READY","generated_at":(self.now-timedelta(minutes=5)).isoformat(),
            "result":{"discovery_coverage":{"calendar_status":"PUBLISHED_SESSION","calendar_checked_on":today.isoformat(),"expected_session":self.day},
            "price_volume_review":{"downside_items":[pressure]},"breakout_review":{"items":[breakout]}}}
        self.snapshot={"enabled":True,"sections":[self.section]}

    def test_market_alerts_use_existing_dated_adjusted_observations(self):
        rows=public_research_alerts.market_alerts(self.snapshot,self.now)
        self.assertEqual(len(rows),2)
        self.assertTrue(all(row["source_url"] is None for row in rows))
        self.assertTrue(all(row["category"]=="RISK_WARNING" for row in rows))
        a=[notifications.ResearchAlert.model_validate(row) for row in rows]
        self.section["generated_at"]=self.now.isoformat()
        b=[notifications.ResearchAlert.model_validate(row) for row in public_research_alerts.market_alerts(self.snapshot,self.now)]
        self.assertEqual([notifications._revision(x) for x in a],[notifications._revision(x) for x in b])
        self.section["status"]="STALE"
        self.assertEqual(public_research_alerts.market_alerts(self.snapshot,self.now),[])

    def test_withholds_unidentified_raw_or_older_events(self):
        self.section["result"]["price_volume_review"]["downside_items"][0]["price_volume_pressure"]["adjustment_status"]="RAW_UNADJUSTED"
        self.section["result"]["breakout_review"]["items"][0]["followthrough"]["events"][0]["reentry_date"]=self.prior
        self.assertEqual(public_research_alerts.market_alerts(self.snapshot,self.now),[])

    def test_calendar_reminder_is_bounded_and_schedule_revision_is_distinct(self):
        calendar={"status":"CURRENT_SCHEDULE","source_url":economic_calendar.SOURCE_PAGE,"retrieved_at":self.now.isoformat(),
            "events":[{"id":"a"*40,"headline":"Consumer Price Index","status":"SCHEDULED","review_window":True,
             "scheduled_at":(self.now+timedelta(hours=4)).isoformat()}]}
        first=public_research_alerts.calendar_alerts(calendar,self.now)
        self.assertEqual(len(first),1)
        self.assertEqual(first[0]["source_url"],economic_calendar.SOURCE_PAGE)
        calendar["events"][0]["scheduled_at"]=(self.now+timedelta(hours=5)).isoformat()
        self.assertNotEqual(first[0]["id"],public_research_alerts.calendar_alerts(calendar,self.now)[0]["id"])
        self.assertEqual(public_research_alerts.calendar_alerts(calendar,self.now+timedelta(hours=6)),[])

    def test_imported_alert_cannot_drop_source_url(self):
        row=public_research_alerts.market_alerts(self.snapshot,self.now)[0]
        with self.assertRaises(ValueError):
            notifications.Alert.model_validate(row)

    def test_existing_feed_includes_internal_reminders_without_fake_links(self):
        rows=public_research_alerts.market_alerts(self.snapshot,self.now)
        with patch("app.notifications._load",return_value=[]),patch("app.autonomous_research.config",return_value=(True,900)),patch("app.autonomous_research.read_market_snapshot",return_value=self.snapshot),patch("app.automatic_news.alerts",return_value=[]),patch("app.global_releases.alerts",return_value=[]),patch("app.public_research_alerts.market_alerts",return_value=rows),patch("app.economic_calendar.read",return_value={}),patch("app.public_alert_history.read",return_value=[]):
            badge=notifications.summary()
            feed=notifications.details()
            self.assertEqual(badge["total"],2)
            self.assertNotIn("alerts",badge)
            self.assertEqual(set(badge["revision_keys"]),{r["id"] for r in rows})
            self.assertTrue(all(a["publication_basis"]=="RESEARCH_SNAPSHOT" and a["source_url"] is None for a in feed["alerts"]))


class LifecycleAlertTest(unittest.TestCase):
    def test_only_exact_current_changed_public_decisions_generate_stable_reminders(self):
        from app import public_research_alerts as alerts,decision_lifecycle as lifecycle,decision_quality as q
        from datetime import datetime,timezone,timedelta
        instant=datetime(2026,12,9,6,tzinfo=timezone.utc)
        row={"isin":"INE002A01018","as_of":"2026-12-08","qualified":False,
            "lifecycle":{"status":"EVIDENCE_LOST_REVIEW","original_state":"PRIORITY_RESEARCH",
                "current_state":"EVIDENCE_INCOMPLETE","published_at":"2026-12-01T06:00:00+00:00"},
            "decision_quality":{"methodology":q.VERSION,"state":"EVIDENCE_INCOMPLETE"}}
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-12-09","stocks":[row],"funds":[],
            "lifecycle_review":{"methodology":lifecycle.VERSION,"status":"CURRENT_REVIEW"},
            "decision_quality":{"methodology":q.VERSION}}
        first=alerts.lifecycle_alerts(report,instant)
        self.assertEqual(len(first),1)
        self.assertIn("not proof",first[0]["description"])
        self.assertEqual(first[0]["id"],alerts.lifecycle_alerts(report,instant+timedelta(minutes=10))[0]["id"])
        report["stocks"]=[row,row]
        self.assertEqual(alerts.lifecycle_alerts(report,instant),[])
        report["stocks"]=[row];report["decision_quality"]["status"]="UNAVAILABLE"
        self.assertEqual(alerts.lifecycle_alerts(report,instant),[])
