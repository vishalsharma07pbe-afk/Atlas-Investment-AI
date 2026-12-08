import unittest
from datetime import datetime,timezone
from unittest.mock import patch
from app import fund_underlying_research as research,autonomous_research as coordinator

NOW=datetime(2026,11,25,5,tzinfo=timezone.utc)
A="INE002A01018"
B="INE009A01021"
C="INE242A01010"

def report(isin,period="2026",previous="2025",profit=120,scope="consolidated"):
    return {"isin":isin,"available_sections":3,"sections":{
      "profile":{"status":"AVAILABLE","data":{"sector":"Example sector"}},
      "income_statement":{"status":"AVAILABLE","data":{"statement_type":scope,"time_period":"yearly","units":"crore",
        "rows":[{"name":"net profit","history":[{"period":"Mar "+previous,"value":100},{"period":"Mar "+period,"value":profit}]}]}},
      "ratios":{"status":"AVAILABLE","data":[{"name":"P/E","company_value":20,"sector_value":10,"unit":"RATIO","sector_unit":"RATIO"}]}}}

class FundUnderlyingResearchTests(unittest.TestCase):
    def test_weighted_directions_and_periods_are_not_mixed(self):
        holdings=[{"isin":A,"weight_percent":40},{"isin":B,"weight_percent":25},{"isin":C,"weight_percent":10}]
        result=research.summarize(holdings,NOW,{A:report(A),B:report(B,profit=-20),C:report(C,"2025","2024")})
        self.assertEqual(result["cached_report_weight_percent"],75)
        # Mar 2025 is more than 18 months old in November 2026.
        self.assertEqual(result["annual_statement_weight_percent"],65)
        self.assertEqual(result["deterioration_review_weight_percent"],25)
        self.assertEqual(result["annual_trends"][0]["coverage"],65)
        self.assertEqual(result["annual_trends"][0]["increased"],40)
        self.assertEqual(result["annual_trends"][0]["negative_latest"],25)
        self.assertEqual(result["sector_classified_weight_percent"],75)
        self.assertEqual(result["relative_valuation"][0]["above"],75)
        self.assertEqual(result["relative_valuation"][0]["period_status"],"UNVERIFIED")
        self.assertIsNone(result["forward_earnings_coverage_percent"])
        self.assertIsNone(result["valuation_attractiveness"])

    def test_wrong_identity_and_nonconsolidated_are_excluded(self):
        result=research.summarize([{"isin":A,"weight_percent":40},{"isin":B,"weight_percent":30}],NOW,
                                  {A:report(B),B:report(B,scope="standalone")})
        self.assertEqual(result["annual_trends"],[])
        self.assertEqual(result["cached_report_weight_percent"],30)
        self.assertEqual(research.summarize([{"isin":A,"weight_percent":30}]*2,NOW,{})["status"],"INVALID_HOLDING_IDENTITIES")

    def test_exact_sector_evidence_requires_fresh_matching_upstox_profile(self):
        from datetime import timedelta
        good=report(A)
        good["retrieved_at"]=NOW.isoformat()
        good["sections"]["profile"]["source"]={"provider":"UPSTOX"}
        stale=report(B)
        stale["retrieved_at"]=(NOW-timedelta(hours=25)).isoformat()
        stale["sections"]["profile"]["source"]={"provider":"UPSTOX"}
        result=research.exact_sector_evidence([{"isin":A},{"isin":B},{"isin":C}],NOW,{A:good,B:stale,C:good})
        self.assertEqual(result,{A:{"sector":"Example sector","retrieved_at":NOW.isoformat(),"provider":"UPSTOX"}})

    def test_coordinator_requires_both_permissions_and_reuses_company_cache(self):
        with patch.object(coordinator.fund_portfolios,"permitted",return_value=False),patch.object(coordinator.automatic_company_evidence,"refresh") as refresh:
            self.assertEqual(coordinator._execute_job("FUND_COMPANY_EVIDENCE"),"DISABLED_OR_NOT_AUTHORIZED")
            refresh.assert_not_called()
        # This unit test uses synthetic company evidence, not the runtime
        # snapshot database (whose default path is inside the Docker image).
        with patch.object(coordinator.fund_portfolios,"permitted",return_value=True), \
             patch.object(coordinator.automatic_company_evidence,"permitted",return_value=True), \
             patch.object(coordinator,"_fund_research_targets",return_value={}), \
             patch.object(coordinator.fund_portfolios,"research_identities",return_value=[A,B]), \
             patch.object(coordinator.automatic_company_evidence,"refresh",return_value="PARTIAL") as refresh, \
             patch.object(coordinator,"read_market_snapshot",return_value={"enabled":True,"sections":[]}) as snapshot, \
             patch.object(coordinator.research_jobs,"request_action_rescan") as rescan:
            self.assertEqual(coordinator._execute_job("FUND_COMPANY_EVIDENCE"),"PASS_COMPLETED")
            refresh.assert_called_once_with({"enabled":True,"sections":[]},coordinator._connect,explicit_isins=[A,B])
            snapshot.assert_called_once_with()
            rescan.assert_not_called()

    def test_multi_year_exposure_uses_distinct_holdings_and_fiscal_windows(self):
        def four(isin,profits,cash,month="Mar"):
            row=report(isin)
            def series(name,values):
                return {"name":name,"history":[{"period":f"{month} {y}","value":v}
                    for y,v in zip(range(2023,2027),values)]}
            block={"statement_type":"consolidated","time_period":"yearly","units":"crore"}
            row["sections"]["income_statement"]["data"]={**block,"rows":[
                series("revenue",[100,110,120,130]),series("net profit",profits)]}
            row["sections"]["cash_flow"]={"status":"AVAILABLE","data":{**block,"rows":[series("operating",cash)]}}
            return row
        holdings=[{"isin":A,"weight_percent":40},{"isin":B,"weight_percent":25},{"isin":C,"weight_percent":10}]
        reports={A:four(A,[10,20,30,40],[20,30,40,50]),B:four(B,[40,30,20,10],[10,-5,5,1],"Jun")}
        result=research.summarize(holdings,NOW,reports)["multi_year_quality"]
        self.assertEqual(result["assessed_weight_percent"],65)
        self.assertEqual(result["review_weight_percent"],25)
        self.assertEqual(result["cash_conversion_coverage_percent"],65)
        self.assertEqual(result["exact_equity_weight_percent"],75)
        self.assertEqual(result["unassessed_exact_equity_weight_percent"],10)
        profit=[r for r in result["metrics"] if r["metric"]=="NET_PROFIT"]
        self.assertEqual(len(profit),2)
        self.assertEqual(profit[0]["consistent_increases"],40)
        self.assertEqual(profit[1]["repeated_declines"],25)
        self.assertEqual(result["cash_conversion"][1]["below_profit"],25)
        self.assertEqual(result["cash_conversion"][1]["negative_cash_years"],25)
        self.assertEqual(research.summarize(holdings,NOW,{})["multi_year_quality"]["status"],"INSUFFICIENT_MULTI_YEAR_EVIDENCE")
        self.assertEqual(research.summarize(holdings,NOW,{})["multi_year_quality"]["unassessed_exact_equity_weight_percent"],75)

    def test_historical_weighted_growth_and_margins_keep_coverage_and_periods(self):
        def four(isin,profits,month="Mar"):
            raw=report(isin)
            def series(name,values):
                return {"name":name,"history":[{"period":f"{month} {y}","value":v} for y,v in zip(range(2023,2027),values)]}
            raw["sections"]["income_statement"]["data"]["rows"]=[series("revenue",[100,100,100,100]),series("net profit",profits)]
            return raw
        holdings=[{"isin":A,"weight_percent":40},{"isin":B,"weight_percent":25},{"isin":C,"weight_percent":10}]
        result=research.summarize(holdings,NOW,{A:four(A,[10,20,30,80]),B:four(B,[80,40,20,10]),C:four(C,[-10,10,20,30],"Jun")})
        profit=[x for x in result["multi_year_quality"]["historical_growth"] if x["metric"]=="NET_PROFIT"]
        self.assertEqual(len(profit),1)
        self.assertEqual(profit[0]["coverage_weight_percent"],65)
        self.assertEqual(profit[0]["positive_growth_weight_percent"],40)
        self.assertEqual(profit[0]["negative_growth_weight_percent"],25)
        self.assertAlmostEqual(profit[0]["covered_subset_weighted_cagr_percent"],(40*100-25*50)/65,places=4)
        margins=[x for x in result["historical_margin_changes"] if x["metric"]=="NET_MARGIN"]
        self.assertEqual(len(margins),2)
        self.assertEqual(margins[0]["coverage_weight_percent"],65)
        self.assertEqual(margins[0]["improved_weight_percent"],40)
        self.assertEqual(margins[0]["deteriorated_weight_percent"],25)
        self.assertAlmostEqual(margins[0]["covered_subset_weighted_change_pp"],(40*50-25*10)/65,places=4)
        self.assertEqual(margins[1]["coverage_weight_percent"],10)
        self.assertIsNone(result["forward_earnings_coverage_percent"])
        self.assertIsNone(result["valuation_attractiveness"])
        self.assertEqual(research.summarize([{"isin":A,"weight_percent":60},{"isin":B,"weight_percent":60}],NOW,{})["status"],"INVALID_HOLDING_IDENTITIES")

    def test_historical_cache_reuses_annual_only_and_preserves_freshness(self):
        import json,sqlite3,tempfile
        from pathlib import Path
        from datetime import timedelta
        from app import automatic_company_evidence as company
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"research.sqlite3"
            db=sqlite3.connect(path)
            company._table(db)
            for isin,age in ((A,2),(B,8),(C,0)):
                raw=report(isin)
                stamp=NOW-timedelta(days=age)
                raw["retrieved_at"]=stamp.isoformat()
                raw["sections"]["income_statement"]["source"]={"provider":"UPSTOX"}
                raw["sections"]["profile"]["source"]={"provider":"UPSTOX"}
                db.execute("INSERT INTO automatic_company_evidence VALUES(?,?,?,?,?)",(isin,stamp.isoformat(),stamp.isoformat(),"PARTIAL",json.dumps(raw)))
            db.commit();db.close()
            holdings=[{"isin":A,"weight_percent":40},{"isin":B,"weight_percent":25},{"isin":C,"weight_percent":10}]
            with patch.dict("os.environ",{"ATLAS_RESEARCH_SNAPSHOT_DB":str(path)}),patch.object(company,"permitted",return_value=True):
                loaded=research.load(holdings,NOW)
                self.assertEqual(set(loaded),{A,C})
                self.assertTrue(loaded[A]["historical_cache_only"])
                self.assertEqual(set(loaded[A]["sections"]),{"income_statement"})
                result=research.summarize(holdings,NOW,loaded)
                self.assertEqual(result["cached_report_weight_percent"],10)
                self.assertEqual(result["annual_statement_weight_percent"],50)
                self.assertEqual(result["annual_history_cache_weight_percent"],40)
                self.assertEqual(result["relative_valuation"][0]["coverage"],10)
                self.assertEqual(result["sector_classified_weight_percent"],10)
                self.assertIsNone(result["valuation_attractiveness"])
                self.assertEqual(set(research.exact_sector_evidence(holdings,NOW,loaded)),{C})
            with patch.object(company,"permitted",return_value=False):
                self.assertEqual(research.load(holdings,NOW),{})

    def test_sector_relative_financial_quality_requires_fresh_exact_source_and_groups_units(self):
        from datetime import timedelta
        def ratios(isin,sector,pe,roe,age=0):
            raw=report(isin)
            stamp=(NOW-timedelta(hours=age)).isoformat()
            raw["retrieved_at"]=stamp
            raw["sections"]["profile"]={"status":"AVAILABLE","data":{"sector":sector},"source":{"provider":"UPSTOX","retrieved_at":stamp}}
            raw["sections"]["ratios"]={"status":"AVAILABLE","source":{"provider":"UPSTOX","retrieved_at":stamp},"data":[
                {"name":"P/E","company_value":pe,"sector_value":10,"unit":"RATIO","sector_unit":"RATIO"},
                {"name":"ROE","company_value":roe,"sector_value":10,"unit":"PERCENT","sector_unit":"PERCENT"},
                {"name":"debt/equity","company_value":.5,"sector_value":1,"unit":"RATIO","sector_unit":"RATIO"}]}
            return raw
        holdings=[{"isin":A,"weight_percent":40},{"isin":B,"weight_percent":25},{"isin":C,"weight_percent":10}]
        rows={A:ratios(A,"Banks",20,12),B:ratios(B," banks ",5,8),C:ratios(C,"Industrials",30,15,25)}
        result=research.summarize(holdings,NOW,rows)
        quality=result["sector_relative_financial_quality"]
        self.assertEqual(quality["status"],"REPORTED_UNDATED_COMPARISONS")
        self.assertEqual(len(quality["items"]),3)
        items={r["metric"]:r for r in quality["items"]}
        pe=items["PE"]
        self.assertEqual(pe["sector"],"banks")
        self.assertEqual(pe["coverage_weight_percent"],65)
        self.assertEqual(pe["above_sector_weight_percent"],40)
        self.assertEqual(pe["below_sector_weight_percent"],25)
        self.assertAlmostEqual(pe["covered_subset_weighted_difference"],(40*100-25*50)/65,places=4)
        self.assertEqual(pe["covered_subset_weighted_median"],100)
        self.assertEqual(pe["comparison_unit"],"PERCENT_PREMIUM_DISCOUNT")
        self.assertEqual(items["ROE"]["comparison_unit"],"PERCENTAGE_POINTS")
        self.assertEqual(items["DEBT_EQUITY"]["comparison_unit"],"RATIO_DIFFERENCE")
        self.assertEqual(pe["observation_period"],"UNVERIFIED")
        self.assertIsNone(result["valuation_attractiveness"])
        rows[A]["sections"]["ratios"]["source"]["retrieved_at"]="invalid"
        rows[B]["historical_cache_only"]=True
        result=research.summarize(holdings,NOW,rows)
        self.assertEqual(result["sector_relative_financial_quality"]["status"],"UNAVAILABLE")
        self.assertEqual(result["annual_statement_weight_percent"],75)


    def test_archive_fills_missing_annual_capture_without_reusing_old_profile_or_ratios(self):
        import json,sqlite3,tempfile
        from datetime import timedelta
        from app import automatic_company_evidence as company
        with tempfile.TemporaryDirectory() as folder:
            path=folder+"/research.sqlite3"
            db=sqlite3.connect(path)
            company._table(db)
            old=report(A)
            previous=(NOW-timedelta(days=2)).isoformat()
            old["retrieved_at"]=previous
            old["sections"]["income_statement"]["source"]={"provider":"UPSTOX","endpoint":"/v2/fundamentals/"+A+"/income-statement","retrieved_at":previous}
            company._archive(db,old,A,NOW)
            fresh=report(A)
            fresh["retrieved_at"]=NOW.isoformat()
            fresh["available_sections"]=1
            fresh["sections"]={"profile":{"status":"AVAILABLE","data":{"sector":"New sector"}}}
            db.execute("INSERT INTO automatic_company_evidence VALUES(?,?,?,?,?)",(A,NOW.isoformat(),NOW.isoformat(),"PARTIAL",json.dumps(fresh)))
            db.commit();db.close()
            holdings=[{"isin":A,"weight_percent":40}]
            with patch.dict("os.environ",{"ATLAS_RESEARCH_SNAPSHOT_DB":path}),patch.object(company,"permitted",return_value=True):
                raw=research.load(holdings,NOW)[A]
                self.assertEqual(raw["historical_annual_capture_at"],previous)
                self.assertEqual(set(raw["sections"]),{"profile","income_statement"})
                result=research.summarize(holdings,NOW,{A:raw})
                self.assertEqual(result["cached_report_weight_percent"],40)
                self.assertEqual(result["annual_history_cache_weight_percent"],40)
                self.assertEqual(result["annual_statement_weight_percent"],40)
                self.assertEqual(result["sector_weights"],[{"sector":"New sector","weight_percent":40}])
                self.assertEqual(result["relative_valuation"],[])
