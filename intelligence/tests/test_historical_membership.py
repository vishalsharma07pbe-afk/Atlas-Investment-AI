import json
import unittest
from datetime import date, timedelta

from app import historical_membership as membership


class HistoricalMembershipTests(unittest.TestCase):
    def test_actual_pinned_source_coverage(self):
        result = membership.audit(membership.load())
        self.assertFalse(result["qualified"])
        self.assertEqual(result["status"], "DERIVED_MEMBERSHIP_OBSERVED")
        narrow, broad = result["indices"][217], result["indices"][221]
        self.assertEqual(narrow["intervals"], 84)
        self.assertEqual(narrow["weekdays_checked"], 1809)
        self.assertEqual(narrow["weekdays_at_target"], 1809)
        self.assertTrue(narrow["membership_count_consistent"])
        self.assertEqual(broad["intervals"], 1170)
        self.assertEqual(broad["distinct_symbols"], 983)
        self.assertEqual((broad["min_members"], broad["max_members"]), (498, 510))
        self.assertEqual(broad["weekdays_at_target"], 260)
        self.assertFalse(broad["membership_count_consistent"])

    def test_half_open_intervals_and_cutoff(self):
        loaded = membership.load()
        for symbol, start, end, _, _ in loaded["indices"][217]:
            if end and membership.START < end <= membership.CUTOFF:
                self.assertIn(symbol, membership.members_on(loaded, 217, end - timedelta(days=1)))
                same_day_reentry = any(r[0] == symbol and r[1] == end for r in loaded["indices"][217])
                self.assertEqual(symbol in membership.members_on(loaded, 217, end), same_day_reentry)
        with self.assertRaises(ValueError):
            membership.members_on(loaded, 217, membership.CUTOFF + timedelta(days=1))
        with self.assertRaises(ValueError):
            membership.members_on(loaded, 217, date(2019, 12, 31))

    def test_actual_reconciliation_and_official_corrections(self):
        source = membership.load()
        day = date(2020, 3, 19)
        self.assertIn("YESBANK", membership.members_on(source, 217, day))
        updated = membership.corrected(source)
        self.assertNotIn("YESBANK", membership.members_on(updated, 217, day))
        self.assertIn("SHREECEM", membership.members_on(updated, 217, day))
        self.assertIn("SWSOLAR", membership.members_on(updated, 221, day))
        self.assertIn("FSC", membership.members_on(source, 221, date(2020, 3, 27)))
        self.assertNotIn("FSC", membership.members_on(updated, 221, date(2020, 3, 27)))
        self.assertEqual(len(updated["corrections"]), 5)
        documents = membership.load_events()
        self.assertEqual(len(documents), 45)
        self.assertTrue(all(d["release_date"] <= d["effective_date"] for d in documents))
        result = membership.reconcile(updated, documents)
        self.assertEqual(result["official_printed_date_review_count"], 12)
        self.assertEqual(result["derived_date_count"], 33)
        self.assertEqual(result["indices"][217]["matching_transition_dates"], 12)
        self.assertEqual(result["indices"][217]["matching_symbol_transitions"], 32)
        self.assertEqual(result["indices"][217]["discrepancy_dates"], [])
        self.assertEqual(result["indices"][221]["transition_dates"], 48)
        self.assertEqual(result["indices"][221]["matching_transition_dates"], 36)
        self.assertEqual(len(result["indices"][221]["discrepancy_dates"]), 12)
        self.assertEqual(result["indices"][221]["matching_symbol_transitions"], 760)
        self.assertEqual(result["indices"][221]["interval_only_transitions"], 14)
        self.assertEqual(result["indices"][221]["announcement_only_transitions"], 3)
        self.assertEqual(result["verified_symbol_change_count"], 6)
        unmatched = result["indices"][221]["discrepancies"]
        self.assertTrue(any(r["date"] == "2022-09-30" and
                            "MSUMI" in r["announcement_only_symbols"] for r in unmatched))
        self.assertFalse(any(r["date"] == "2024-03-28" for r in unmatched))
        self.assertFalse(result["qualified"])
        self.assertIn("IDEA", membership.members_on(updated, 221, date(2025, 1, 1)))
        self.assertFalse(any(r["date"] == "2026-09-30" for r in unmatched))
        self.assertTrue(any("PRSMJOHNSN" in r["announcement_only_symbols"] for r in unmatched))
        review = membership.broad_identity_review(updated, result)
        self.assertEqual(len(review["alias_conflicts"]), 11)
        self.assertFalse(review["qualified"])
        self.assertEqual({x["symbol"] for x in review["confirmed_missing_events"]}, {"MSUMI", "PRSMJOHNSN"})
        reconstruction = membership.reconstruct_alias_candidates(updated, documents, result)
        self.assertEqual(reconstruction["candidate_count"], 11)
        self.assertEqual(reconstruction["remaining_discrepancy_dates"],
                         ["2022-09-30", "2022-11-14", "2023-02-06", "2024-09-30"])
        self.assertFalse(reconstruction["independently_verified"])
        angel = next(r for r in reconstruction["candidates"] if r["old_symbol"] == "ANGELBRKG")
        self.assertEqual(angel["interval_candidates"][0]["from"], "2021-03-31")
        self.assertEqual(angel["interval_candidates"][0]["start_basis"], "DATED_DERIVED_ANNOUNCEMENT")
        self.assertFalse(angel["qualified"])
        self.assertEqual(len(result["indices"][221]["discrepancy_dates"]), 12)
        self.assertFalse(membership.research_report()["replay_readiness"]["membership_attested"])

    def test_correction_requires_original_source_boundary(self):
        loaded = membership.corrected(membership.load())
        with self.assertRaisesRegex(ValueError, "CORRECTION_SOURCE_CHANGED"):
            membership.corrected(loaded)

    def test_provenance_and_duplicate_rejected(self):
        root = json.loads(membership.PATH.read_bytes())
        root["rows"].append(root["rows"][0])
        with self.assertRaisesRegex(ValueError, "OVERLAPPING_MEMBERSHIP_INTERVAL"):
            membership.parse(json.dumps(root).encode())
        root = json.loads(membership.PATH.read_bytes())
        root["source_blob_sha1"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "MEMBERSHIP_PROVENANCE"):
            membership.parse(json.dumps(root).encode())


if __name__ == "__main__":
    unittest.main()
