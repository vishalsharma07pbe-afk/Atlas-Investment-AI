import unittest
from datetime import date,timedelta
from app import historical_fundamentals as f,long_history_validation as h
from test_long_history_validation import fixture

TODAY=date(2027,1,1)

def vintages(root):
    # Twenty-one companies make sector-relative percentiles possible.
    names=root["sessions"][0]["members"]
    extra=["INE"+str(i).zfill(9) for i in range(len(names),21)]
    for row in root["sessions"]:
        template=row["observations"][names[0]]
        row["members"].extend(extra)
        for isin in extra:row["observations"][isin]=template[:]
    rows=[]
    for j,isin in enumerate(root["sessions"][0]["members"]):
        for year in range(2016,2026):
            y=year-2015
            rows.append({"isin":isin,"period_end":f"{year}-03-31","known_on":f"{year}-06-30",
                "source_sha256":format(j*100+year,"064x"),"sector":"INDUSTRIAL","scope":"CONSOLIDATED","units":"INR_CRORE",
                "facts":{"profit":10+y+j,"revenue":100+10*y,"cash":20+y+j,"assets":100+y,
                    "gross_profit":30+6*y,"long_debt":30-y,"current_assets":30+y,"current_liabilities":15,
                    "issuance":0,"dividends":-2,"repurchases":0}})
    last=root["sessions"][-1]["date"]
    return {"methodology":f.VERSION,"point_in_time_attested":True,"rows":[r for r in rows if r["known_on"]<=last]}

class HistoricalFundamentalsTests(unittest.TestCase):
    def test_missing_vintages_do_not_relabel_price_only_results(self):
        root=fixture()
        result=f.replay(root,h.parse(root,TODAY),TODAY)
        self.assertEqual(result["status"],"AWAITING_AUTHORIZED_FUNDAMENTAL_VINTAGES")
        self.assertFalse(result["qualified"])

    def test_revision_cannot_leak_into_prior_signal_or_fill_missing_leaves(self):
        root=fixture();root["fundamental_vintages"]=vintages(root)
        original=root["fundamental_vintages"]["rows"][2]
        amended={**original,"known_on":"2018-08-01","source_sha256":"e"*64,"facts":{"profit":-50}}
        root["fundamental_vintages"]["rows"].append(amended)
        parsed=h.parse(root,TODAY)
        data=f.parse(root,parsed,TODAY)[original["isin"]]
        before,_,_=f.inputs_at(data,date(2018,8,1))
        after,_,_=f.inputs_at(data,date(2018,8,2))
        self.assertNotEqual(before["profit"]["2018-03"],-50)
        self.assertEqual(after["profit"]["2018-03"],-50)
        self.assertNotIn("2018-03",after["cash"])
        root["fundamental_vintages"]["rows"].append(amended)
        with self.assertRaisesRegex(ValueError,"AMBIGUOUS"):f.parse(root,parsed,TODAY)

    def test_integrated_five_year_fixed_factor_replay_and_costs(self):
        root=fixture();root["fundamental_vintages"]=vintages(root)
        out=h.replay(root,TODAY)["fundamental_validation"]
        self.assertEqual(out["status"],"DESCRIPTIVE_FUNDAMENTAL_REPLAY")
        self.assertFalse(out["qualified"])
        for lane in f.LANES:
            result=out["lanes"][lane]
            self.assertGreater(result["ready_months"],50)
            self.assertEqual(len(result["chronological_windows"]),2)
            costs=result["cost_sensitivity"]
            self.assertEqual([r["cost_bps_per_side"] for r in costs],[15,30,60])
            self.assertGreater(costs[0]["matched_control_cagr_percent"],costs[2]["matched_control_cagr_percent"])

    def test_insufficient_evidence_never_selects_current_survivors(self):
        root=fixture();section=vintages(root)
        keep=root["sessions"][0]["members"][:2]
        section["rows"]=[r for r in section["rows"] if r["isin"] in keep]
        root["fundamental_vintages"]=section;parsed=h.parse(root,TODAY)
        out=f.replay(root,parsed,TODAY)
        self.assertEqual(out["status"],"INSUFFICIENT_MATCHED_VINTAGES")
        for lane in f.LANES:self.assertEqual(out["lanes"][lane]["ready_months"],0)
