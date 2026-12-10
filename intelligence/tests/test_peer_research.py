import unittest
from app.peer_research import summarize,selected

TARGET="INE002A01018"
PEERS=["INE242A01010","INE009A01021","INE467B01029"]

def report(isin,revenue=100,margin=20,period="2026-03",sector="Refineries"):
    base={"period_basis":"DECLARED_ANNUAL_MONTH_END","statement_type":"consolidated",
          "latest_period_may_be_stale":False,"latest_period":period,
          "previous_period":"2025-03","unit":"crore"}
    return {"isin":isin,"sections":{"profile":{"status":"AVAILABLE","data":{"sector":sector}},
        "competitors":{"status":"AVAILABLE","data":[{"instrument_key":"NSE_EQ|"+p,"sector":sector} for p in PEERS]}},
        "financial_trends":{"items":[{**base,"metric":"REVENUE","latest_value":revenue,"change_percent":10},
            {**base,"metric":"NET_PROFIT","latest_value":revenue*margin/100}]},
        "fundamental_quality":{"derived_metrics":[{"metric":"NET_MARGIN","latest_period":period,"unit":"PERCENT","latest_value":margin}]}}

class PeerResearchTests(unittest.TestCase):
    def test_comparable_three_peer_sample_uses_median_not_market_share(self):
        target=report(TARGET)
        peers={p:report(p,r,m) for p,r,m in zip(PEERS,[80,120,150],[10,25,30])}
        result=summarize(target,peers)
        rows={r["metric"]:r for r in result["metrics"]}
        self.assertEqual(result["status"],"SAMPLED_PEER_COMPARISON")
        self.assertEqual(rows["REVENUE"]["peer_median"],120)
        self.assertEqual(rows["REVENUE"]["peers_above"],2)
        self.assertEqual(rows["REVENUE_GROWTH"]["peer_median"],10)
        self.assertEqual(rows["NET_MARGIN"]["peer_median"],25)
        self.assertIn("not a market-leadership or market-share ranking",result["notice"])

    def test_incompatible_period_or_sector_withholds_comparison(self):
        peers={p:report(p) for p in PEERS}
        peers[PEERS[0]]=report(PEERS[0],period="2025-12")
        self.assertEqual(summarize(report(TARGET),peers)["metrics"],[])
        peers[PEERS[0]]=report(PEERS[0],sector="Banks")
        self.assertEqual(summarize(report(TARGET),peers)["cached_same_sector_count"],2)

    def test_self_duplicate_wrong_sector_and_invalid_identity_excluded(self):
        target=report(TARGET)
        target["sections"]["competitors"]["data"]=[
            {"instrument_key":"NSE_EQ|"+TARGET,"sector":"Refineries"},
            {"instrument_key":"NSE_EQ|"+PEERS[0],"sector":"Refineries"},
            {"instrument_key":"BSE_EQ|"+PEERS[0],"sector":"Refineries"},
            {"instrument_key":"NSE_EQ|"+PEERS[1],"sector":"Banks"},
            {"instrument_key":"NSE_FO|"+PEERS[2],"sector":"Refineries"}]
        self.assertEqual(selected(target),[(PEERS[0],"NSE_EQ|"+PEERS[0])])

    def test_stale_source_trend_cannot_support_margin(self):
        peers={p:report(p) for p in PEERS}
        peers[PEERS[0]]["financial_trends"]["items"][1]["latest_period_may_be_stale"]=True
        rows={r["metric"] for r in summarize(report(TARGET),peers)["metrics"]}
        self.assertNotIn("NET_MARGIN",rows)
        self.assertIn("REVENUE",rows)

    def test_peer_valuation_requires_industry_identity_source_and_retrieval_window(self):
        def multiples(isin,pe=10,pb=2,ev=8):
            row=report(isin)
            row["sections"]["profile"]["data"]["industry"]="Oil refining"
            row["sections"]["ratios"]={"status":"AVAILABLE","source":{"provider":"UPSTOX",
                "endpoint":f"/v2/fundamentals/{isin}/key-ratios","retrieved_at":"2026-11-25T10:00:00+00:00"},
                "data":[{"name":name,"company_value":value,"unit":"RATIO"} for name,value in
                        (("P/E",pe),("P/B",pb),("EV/EBITDA",ev))]}
            return row
        target=multiples(TARGET,8)
        target["fundamental_quality"]["status"]="REVIEW_REQUIRED"
        target["fundamental_quality"]["warnings"]=["NET_PROFIT_DETERIORATION_REVIEW"]
        peers={p:multiples(p,pe) for p,pe in zip(PEERS,[10,20,30])}
        result=summarize(target,peers)["valuation_research"]
        by={m["metric"]:m for m in result["metrics"]}
        self.assertEqual(result["status"],"UNDATED_PEER_MULTIPLES")
        self.assertEqual(by["PE"]["peer_median"],20)
        self.assertEqual(by["PE"]["premium_discount_percent"],-60)
        self.assertEqual(by["PE"]["peer_min"],10)
        self.assertEqual(by["PE"]["peer_max"],30)
        self.assertEqual(result["review_prompt"],"DISCOUNT_WITH_REPORTED_DETERIORATION_REVIEW")
        self.assertFalse(result["valuation_eligible"])
        self.assertIsNone(result["fair_value"])
        from copy import deepcopy
        for kind in ("industry","source","stamp","duplicate","negative","unit"):
            altered=deepcopy(peers)
            peer=altered[PEERS[0]]
            ratios=peer["sections"]["ratios"]
            if kind=="industry":
                peer["sections"]["profile"]["data"]["industry"]="Other"
            elif kind=="source":
                ratios["source"]["endpoint"]="/v2/fundamentals/"+TARGET+"/key-ratios"
            elif kind=="stamp":
                ratios["source"]["retrieved_at"]="2026-11-23T10:00:00+00:00"
            elif kind=="duplicate":
                ratios["data"].append(dict(ratios["data"][0]))
            elif kind=="negative":
                ratios["data"][0]["company_value"]=-1
            else:
                ratios["data"][0]["unit"]="PERCENT"
            self.assertNotIn("PE",{m["metric"] for m in summarize(target,altered)["valuation_research"]["metrics"]},kind)
        altered=deepcopy(peers)
        altered[PEERS[0]]["sections"]["ratios"]["source"]["retrieved_at"]="2026-11-24T15:00:00+00:00"
        altered[PEERS[1]]["sections"]["ratios"]["source"]["retrieved_at"]="2026-11-26T02:00:00+00:00"
        self.assertEqual(summarize(target,altered)["valuation_research"]["metrics"],[])

    def test_separate_cached_industry_sample_needs_exact_fresh_classification(self):
        from datetime import datetime,timezone,timedelta
        from app.peer_research import industry_sample
        instant=datetime(2026,11,26,10,tzinfo=timezone.utc)
        def classified(isin,revenue):
            value=report(isin,revenue)
            value["retrieved_at"]=instant.isoformat()
            block=value["sections"]["profile"]
            block["data"]["industry"]="Oil refining"
            block["source"]={"provider":"UPSTOX","endpoint":"/v2/fundamentals/"+isin+"/profile","retrieved_at":instant.isoformat()}
            value["sections"]["competitors"]={"status":"UNAVAILABLE","data":None}
            return value
        target=classified(TARGET,100)
        cohort={p:("NSE_EQ|"+p,classified(p,v)) for p,v in zip(PEERS,(80,120,150))}
        result=industry_sample(target,cohort,instant)
        self.assertEqual(result["status"],"CACHED_INDUSTRY_COMPARISON")
        self.assertEqual(result["matching_cached_count"],3)
        self.assertEqual(result["metrics"][0]["peer_median"],120)
        self.assertFalse(result["market_leadership_verified"])
        self.assertFalse(result["valuation_eligible"])
        self.assertEqual(selected(target),[])
        cohort[PEERS[0]][1]["sections"]["profile"]["source"]["retrieved_at"]=(instant-timedelta(hours=25)).isoformat()
        self.assertEqual(industry_sample(target,cohort,instant)["metrics"],[])
        cohort[PEERS[0]][1]["sections"]["profile"]["source"]["retrieved_at"]=instant.isoformat()
        cohort[PEERS[0]][1]["sections"]["profile"]["data"]["industry"]="Banks"
        self.assertEqual(industry_sample(target,cohort,instant)["matching_cached_count"],2)

    def test_documented_sector_only_profile_never_becomes_industry_or_valuation(self):
        from datetime import datetime,timezone,timedelta
        from app.peer_research import sector_sample,industry_sample,fresh_sector,fresh_classification
        instant=datetime(2026,11,26,10,tzinfo=timezone.utc)
        def classified(isin,revenue):
            value=report(isin,revenue)
            value["retrieved_at"]=instant.isoformat()
            value["sections"]["profile"]["source"]={"provider":"UPSTOX","endpoint":"/v2/fundamentals/"+isin+"/profile","retrieved_at":instant.isoformat()}
            value["sections"]["competitors"]={"status":"UNAVAILABLE","data":None}
            return value
        target=classified(TARGET,100)
        cohort={p:("NSE_EQ|"+p,classified(p,v)) for p,v in zip(PEERS,(80,120,150))}
        self.assertEqual(fresh_sector(target,instant),"refineries")
        self.assertIsNone(fresh_classification(target,instant))
        result=sector_sample(target,cohort,instant)
        self.assertEqual(result["status"],"CACHED_SECTOR_COMPARISON")
        self.assertEqual(result["classification_basis"],"PROVIDER_SECTOR_ONLY")
        self.assertEqual(result["metrics"][0]["peer_median"],120)
        self.assertIsNone(result["industry"])
        self.assertFalse(result["market_leadership_verified"])
        self.assertEqual(result["valuation_research"]["metrics"],[])
        self.assertEqual(industry_sample(target,cohort,instant)["metrics"],[])
        cohort[PEERS[0]][1]["sections"]["profile"]["source"]["retrieved_at"]=(instant-timedelta(hours=25)).isoformat()
        self.assertEqual(sector_sample(target,cohort,instant)["metrics"],[])

    def test_peer_distribution_is_descriptive_and_tie_aware(self):
        target=report(TARGET,100)
        peers={p:report(p,r) for p,r in zip(PEERS,(80,100,120))}
        rows={r["metric"]:r for r in summarize(target,peers)["metrics"]}
        distribution=rows["REVENUE"]["distribution"]
        self.assertEqual(distribution["peer_percentile"],50)
        self.assertEqual(distribution["peer_q1"],90)
        self.assertEqual(distribution["peer_q3"],110)
        self.assertEqual(distribution["peers_equal"],1)
        self.assertEqual(rows["REVENUE_GROWTH"]["distribution"]["peer_percentile"],50)
        self.assertEqual(rows["REVENUE"]["peer_count"],3)
        self.assertFalse(summarize(target,peers)["valuation_research"]["valuation_eligible"])

    def test_cash_and_balance_peer_metrics_require_exact_reported_basis(self):
        def company(isin,ratio):
            row=report(isin)
            base=row["financial_trends"]["items"][0]
            row["financial_trends"]["items"].extend([{**base,"metric":"OPERATING_CASH_FLOW"},{**base,"metric":"TOTAL_LIABILITIES"},{**base,"metric":"TOTAL_ASSETS"}])
            row["fundamental_quality"]["derived_metrics"].extend([
                {"metric":"OPERATING_CASH_TO_PROFIT","latest_period":"2026-03","unit":"RATIO","latest_value":ratio},
                {"metric":"REPORTED_LIABILITIES_TO_ASSETS","latest_period":"2026-03","unit":"PERCENT","latest_value":40}])
            return row
        target=company(TARGET,1.1);peers={p:company(p,v) for p,v in zip(PEERS,(.8,1,1.2))}
        rows={v["metric"]:v for v in summarize(target,peers)["metrics"]}
        self.assertEqual(rows["OPERATING_CASH_TO_PROFIT"]["peer_median"],1)
        self.assertEqual(rows["REPORTED_LIABILITIES_TO_ASSETS"]["peer_median"],40)
        peers[PEERS[0]]["financial_trends"]["items"][-1]["statement_type"]="standalone"
        self.assertNotIn("REPORTED_LIABILITIES_TO_ASSETS",{v["metric"] for v in summarize(target,peers)["metrics"]})
