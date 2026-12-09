import unittest
from unittest.mock import patch
from datetime import date,datetime,timezone,timedelta
from app import shareholding_recovery as s,nse_pledge_filings as p
from test_nse_pledge_filings import html,ISIN,PERIOD,TODAY,URL

class ShareholdingRecoveryTests(unittest.TestCase):
    def test_alternate_requires_distinct_official_archive_and_actual_capital(self):
        lead={"period":PERIOD.isoformat(),"source_url":URL,"index_sha256":"a"*64}
        other=URL.replace("_123_","_124_")
        for url in (URL,"https://example.com/corporate/ixbrl/SHP_123_iXBRL_WEB.html"):
            with self.assertRaises(ValueError):s.extract(html(),ISIN,lead,url,TODAY)
        with self.assertRaises(ValueError):s.extract(html(),ISIN,lead,other,TODAY)
        cap={"status":"REPORTED_FULL_CONVERSION_CAPITAL","outstanding_shares":100,"fully_paid_shares":100,
             "partly_paid_shares":0,"depositary_receipt_shares":0,"convertible_shares":0,
             "warrant_shares":0,"esop_shares":0,"fully_diluted_shares":100}
        with patch.object(p,"parse",return_value={"isin":ISIN,"period":PERIOD.isoformat(),"share_capital":cap}) as parse:
            result=s.extract(html(),ISIN,lead,other,TODAY)
            parse.assert_called_once_with(html(),ISIN,PERIOD,TODAY)
        self.assertFalse(result["qualified"])
        self.assertEqual(result["status"],s.STATUS)
        self.assertEqual(result["native_source_url"],URL)

    def test_revoked_grant_never_reads_cache(self):
        with patch.object(p,"permitted",return_value=False):
            self.assertEqual(s.pending_targets({"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY"},
                lambda:self.fail("revoked cache access"),datetime.now(timezone.utc)),{})

    def test_alternative_requires_signed_independent_exact_revision_and_capital_chain(self):
        from app import integrated_valuation as v,analyst_source_discovery
        cap={"status":"REPORTED_FULL_CONVERSION_CAPITAL","outstanding_shares":100,"fully_paid_shares":100,
             "partly_paid_shares":0,"depositary_receipt_shares":0,"convertible_shares":0,
             "warrant_shares":0,"esop_shares":0,"fully_diluted_shares":100}
        share={"isin":ISIN,"period":PERIOD.isoformat(),"source_url":URL.replace("_123_","_124_"),
               "source_sha256":"a"*64,"native_source_url":URL,"index_sha256":"b"*64,
               "status":s.STATUS,"qualified":False,"share_capital":cap}
        proof={k:share[k] for k in ("isin","period","source_url","source_sha256","native_source_url","index_sha256")}
        review={"_basis_version":v.SIGNED_VERSION,"_signed_issuer_review_sha256":"c"*64,
                "share_sha256":share["source_sha256"],"_verified_capital_bridge":{"schema":v.CAPITAL_BRIDGE_VERSION},
                "_verified_alternative_shareholding":{**proof,"publisher_revision_equivalence_reviewed":True,"document_independently_verified":True}}
        with patch.object(p,"permitted",return_value=True),patch.object(analyst_source_discovery,"enabled",return_value=True):
            self.assertTrue(v.reviewed_share_receipt(share,review))
            self.assertFalse(v.reviewed_share_receipt(share,{}))
            self.assertFalse(v.reviewed_share_receipt({**share,"index_sha256":"d"*64},review))
            self.assertFalse(v.reviewed_share_receipt({**share,"source_sha256":"d"*64},review))
            self.assertFalse(v.reviewed_share_receipt(share,{**review,"_verified_capital_bridge":{}}))
        with patch.object(p,"permitted",return_value=False):
            self.assertFalse(v.reviewed_share_receipt(share,review))
