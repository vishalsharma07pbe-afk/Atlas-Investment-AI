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
