import unittest
from datetime import date
from app.capability_evidence import summarize
from app.stock_price_experiment import holdout_diagnostics
from random import Random
from math import exp

class CapabilityEvidenceTests(unittest.TestCase):
    def test_source_optional_and_conflicting_financials_remain_distinct(self):
        today=date(2026,12,10);i="INE002A01018";h="a"*64
        report={"isin":i,"qualified":False,"review_findings":[],"observations":[{"exchange":"NSE","id":1,"as_of":"2026-12-09","adjustment_status":"ADJUSTED"}],"bracket_research":[{"exchange":"NSE","id":1,"isin":i,"as_of":"2026-12-09","history_fingerprint":h}],
            "quantitative_factor_review":{"financial_reconciliation":{"qualified":False,"status":"ISSUER_REPORTED_ONLY","issuer_source_sha256":h,"period":"2026-03-31","issuer_facts":{"REVENUE":100}}}}
        overview={"scope":"PUBLIC_MARKET_RESEARCH_ONLY","enabled":True,"investment_analyst":{"methodology":"INVESTMENT-ANALYST-1","research_date":today.isoformat(),"stocks":[],"funds":[]},"company_reports":{"items":{i:report}}}
        result=summarize(overview,today)
        assert result["stocks"]["adjusted_technical_by_venue"]["NSE"]["observations"]==1
        assert result["stocks"]["adjusted_technical_by_venue"]["BSE"]["observations"]==0
        assert result["stocks"]["annual_financials"]["observations"]==1
        assert result["stocks"]["conditional_valuation"]["observations"]==0
        assert result["investment_qualification"]=="NOT_CERTIFIED"
        report["quantitative_factor_review"]["financial_reconciliation"]["status"]="ISSUER_SOURCE_CONFLICT"
        result=summarize(overview,today)
        assert result["stocks"]["annual_financials"]["state"]=="CONFLICT_REVIEW_REQUIRED"
        assert result["stocks"]["annual_financials"]["observations"]==0
        assert result["stocks"]["adjusted_technical_by_venue"]["NSE"]["observations"]==1
        overview["investment_analyst"]["research_date"]="2026-12-09"
        assert summarize(overview,today)["stocks"]["adjusted_technical_by_venue"]["NSE"]["observations"]==0
    
    def test_provider_ownership_does_not_count_as_official(self):
        today=date(2026,12,10);i="INE002A01018"
        from app.shareholding_research import CATEGORIES
        stamp="2026-12-10T06:00:00+00:00"
        company={"isin":i,"retrieved_at":stamp,"sections":{"shareholding":{"status":"AVAILABLE","source":{"provider":"UPSTOX","retrieved_at":stamp},"data":[{"name":k,"history":[{"period":"Sep 2026","value":20},{"period":"Jun 2026","value":20}]} for k in CATEGORIES]}}}
        report={"isin":i,"qualified":False,"review_findings":[],"company_evidence":company}
        overview={"scope":"PUBLIC_MARKET_RESEARCH_ONLY","enabled":True,"investment_analyst":{"methodology":"INVESTMENT-ANALYST-1","research_date":today.isoformat()},"company_reports":{"items":{i:report}}}
        stocks=summarize(overview,today)["stocks"]
        self.assertEqual(stocks["provider_reported_ownership"]["observations"],1)
        self.assertEqual(stocks["ownership"]["observations"],0)
        self.assertFalse(stocks["provider_reported_ownership"]["qualified"])
        report["review_findings"]=["CONFLICTING_COMPANY_SOURCE_CAPTURE"]
        self.assertEqual(summarize(overview,today)["stocks"]["provider_reported_ownership"]["observations"],0)
    def test_daily_adjusted_observations_use_capability_contract_without_promoting_strict_gate(self):
        today=date(2026,12,10)
        overview={"scope":"PUBLIC_MARKET_RESEARCH_ONLY","enabled":True,
            "investment_analyst":{"methodology":"INVESTMENT-ANALYST-1","research_date":today.isoformat()},
            "strategy_validation":{"daily_adjusted_history":{"methodology":"QSA-DAILY-ADJUSTED-OBSERVATIONS-1",
                "qualified":False,"venues":{"NSE":{"regular":2,"official_special":3}}}}}
        stock=summarize(overview,today)["stocks"]
        daily=stock["daily_adjusted_history_by_venue"]["NSE"]
        self.assertEqual(daily["state"],"RESEARCH_SAMPLE_OBSERVED")
        self.assertEqual(daily["observations"],5)
        self.assertEqual(daily["regular_session_observations"],2)
        self.assertEqual(daily["official_special_session_observations"],3)
        self.assertFalse(daily["qualified"])
        self.assertEqual(stock["daily_adjusted_history_by_venue"]["BSE"]["state"],"EVIDENCE_REQUIRED")
        self.assertEqual(stock["adjusted_technical_by_venue"]["NSE"]["observations"],0)
        for value in stock.values():
            for row in ([value] if "state" in value else value.values()):
                self.assertTrue({"state","observations","conflicts","remaining_requirement","qualified"}<=row.keys())
        overview["investment_analyst"]["research_date"]="2026-12-09"
        self.assertEqual(summarize(overview,today)["stocks"]["daily_adjusted_history_by_venue"]["NSE"]["observations"],0)

    def test_holdouts_reproducible_no_qualification(self):
        rng=Random(17);prices=[100.]
        for _ in range(440):prices.append(prices[-1]*exp(rng.gauss(.0002,.01)))
        a=holdout_diagnostics(prices)
        assert a==holdout_diagnostics(prices)
        assert a["3M"]["LOGNORMAL"]["windows"]>0
        assert a["3M"]["LOGNORMAL"]["qualified"] is False
        assert a["5Y"]["LOGNORMAL"]["windows"]==0
