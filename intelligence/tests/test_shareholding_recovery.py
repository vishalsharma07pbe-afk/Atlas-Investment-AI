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
