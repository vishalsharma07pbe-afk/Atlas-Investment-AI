import json,tempfile,unittest
from datetime import date
from pathlib import Path
from app import fund_closures as fc, fund_closures_candidate as cand

NAVALL="""Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date

Open Ended Schemes(Equity Scheme - Large Cap Fund)

Example Mutual Fund

100001;INF000000001;-;Example Large Cap Fund;Direct Plan;Growth Option;10.5;10-Dec-2026
100002;INF000000002;-;Example Large Cap Fund;Regular Plan;Growth Option;10.5;10-Dec-2026
100090;INF000000090;-;Old dormant fund;Direct Plan;Growth Option;10.5;01-Jan-2020
"""
HIST="""Scheme Code;Scheme Name;Plan;Option;ISIN Div Payout/ISIN Growth;ISIN Div Reinvestment;Net Asset Value;Date

Open Ended Schemes ( Equity Scheme - Large Cap Fund )

Example Mutual Fund
100001;Example Large Cap Fund;Direct Plan;Growth Option;INF000000001;;9.5;10-Dec-2021
100050;Merged Large Cap Fund;Direct Plan;Growth;INF000000050;;9.5;10-Dec-2021
100051;Merged Large Cap Fund Monthly;Direct Plan;Monthly IDCW;INF000000051;;9.5;10-Dec-2021
100052;No plan fund;;Growth;INF000000052;;9.5;10-Dec-2021
"""

class ParseTests(unittest.TestCase):
    def test_both_layouts_give_same_category_key_and_skip_unclassifiable_rows(self):
        now,ns=cand.parse_listing(NAVALL);then,hs=cand.parse_listing(HIST)
        self.assertEqual(now[100001]["category"],then[100001]["category"])
        self.assertEqual(set(then),{100001,100050})                       # monthly IDCW and no-plan rows are not classifiable
        self.assertEqual((hs["rows"],hs["unclassified"]),(4,2))
        self.assertEqual(now[100090]["plan"],"DIRECT");self.assertEqual(ns["latest_date"],date(2026,12,10))
    def test_snapshot_target_rolls_back_to_a_weekday(self):
        self.assertEqual(cand.snapshot_target(date(2026,12,10),5),date(2021,12,10))   # Friday
        self.assertEqual(cand.snapshot_target(date(2026,12,12),5),date(2021,12,10))   # Sunday 12th -> Fri 10th
        self.assertEqual(cand.snapshot_target(date(2024,2,29),1),date(2023,2,28))

BLANK="""Scheme Code;Scheme Name;Plan;Option;ISIN Div Payout/ISIN Growth;ISIN Div Reinvestment;Net Asset Value;Date

Open Ended Schemes ( Debt Scheme - Liquid Fund )

Example Mutual Fund
200001;Example Liquid Fund;;;INF000000201;;9.5;10-Dec-2021
200002;Example Liquid Fund - Regular Plan - Growth;;;INF000000202;;9.5;10-Dec-2021
200003;Example Liquid Fund;Direct Plan;IDCW (Income Distribution CUM Capital Withdrawal);INF000000203;;9.5;10-Dec-2021
200004;Example Liquid Fund;Regular Plan;Growth Option;INF000000204;;9.5;10-Dec-2021
"""

class NoGuessingTests(unittest.TestCase):
    def test_blank_plan_and_option_stay_unplaced_even_when_the_name_hints_at_them(self):
        schemes,stats=cand.parse_listing(BLANK)
        self.assertEqual(set(schemes),{200004})
        self.assertEqual(stats["unclassified_codes"],{200001,200002,200003})
    def test_unplaced_schemes_that_left_the_listing_are_counted_not_guessed(self):
        now,ns=cand.parse_listing(NAVALL);then,hs=cand.parse_listing(BLANK)
        c,stats=cand.build_candidate(now,date(2026,12,10),{5:(date(2021,12,10),then,hs["unclassified_categories"])},ns["unclassified_codes"])
        self.assertEqual([e["scheme_code"] for e in c["entries"]],[200004])
        self.assertEqual(stats["windows"][5]["no_longer_listed_but_not_placeable"],3)
        self.assertEqual(c["unplaced_no_longer_listed"],[{"category":"Open Ended Schemes(Debt Scheme - Liquid Fund)","years":5,"count":3}])

class CandidateTests(unittest.TestCase):
    def build(self):
        now,ns=cand.parse_listing(NAVALL);then,hs=cand.parse_listing(HIST)
        return cand.build_candidate(now,date(2026,12,10),{5:(date(2021,12,10),then,hs["unclassified_categories"])},ns["unclassified_codes"])
    def test_only_schemes_missing_today_become_candidates_with_no_invented_event(self):
        c,stats=self.build()
        self.assertEqual([e["scheme_code"] for e in c["entries"]],[100050])
        e=c["entries"][0];self.assertEqual((e["event"],e["merged_into_code"],e["listed_in_years"]),("NO_LONGER_LISTED",None,[5]))
        self.assertEqual(stats["windows"][5],{"snapshot_date":"2021-12-10","listed_then":2,"no_longer_listed":1,"no_longer_listed_but_not_placeable":2})
    def test_candidate_is_inert_until_the_owner_attests_it(self):
        c,_=self.build();self.assertIs(c["authorization_attested"],False)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"f.json";p.write_text(json.dumps(c))
            self.assertEqual(fc.load(date(2026,12,11),p)["status"],"INVALID_IGNORED")
            c["authorization_attested"]=True;c["attested_on"]="2026-12-10";p.write_text(json.dumps(c))
            r=fc.load(date(2026,12,11),p);self.assertEqual((r["status"],r["entry_count"]),("VALID",1))
            self.assertEqual(fc.survivorship(r)["counts"],{"Open Ended Schemes(Equity Scheme - Large Cap Fund)|DIRECT|GROWTH":{"5":1}})

if __name__=="__main__":unittest.main()
