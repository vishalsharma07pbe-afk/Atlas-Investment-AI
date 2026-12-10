import unittest,json,tempfile
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from app import yahoo_history_research as y

class YahooLocalResearchTests(unittest.TestCase):
    def test_import_requires_rights_exact_identity_hash_and_calendar(self):
        today=date(2026,12,10);instant=datetime(2026,12,10,12,tzinfo=timezone.utc)
        # Use explicit documentary BSE budget special session with synthetic prices.
        start=today-timedelta(days=400)
        days=[start+timedelta(days=i) for i in range(400)]
        special=date(2026,2,1)
        trading=[d for d in days if d.weekday()<5 or d==special]
        text="Date,Open,High,Low,Close,Adj Close,Volume\n"+"".join(f"{d},100,101,99,100,{100+i/10:.3f},100\n" for i,d in enumerate(trading))
        raw=text.encode()
        entry={"isin":"INE002A01018","exchange":"BSE","symbol":"RELIANCE","yahoo_symbol":"500325.BO","file":"reliance.csv","sha256":sha256(raw).hexdigest(),"currency":"INR","exported_on":"2026-12-10","valid_until":"2026-12-12","permission_reference":"synthetic export permission"}
        snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY"}
        venues={entry["isin"]:[{"exchange":"BSE","symbol":"RELIANCE","id":1,"as_of":"2026-12-09"}]}
        cal={"exchange":"BSE","through":"2026-12-09","days":[{"trade_date":d.isoformat(),"state":"SPECIAL_SESSION_UNSUPPORTED" if d==special else "REGULAR" if d.weekday()<5 else "CLOSED"} for d in days]}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/entry["file"]).write_bytes(raw)
            def save(): (root/y.MANIFEST).write_text(json.dumps({"schema":y.VERSION,"sources":[entry]}))
            save()
            with patch.object(y.company_venues,"collect",return_value=venues),patch.dict("os.environ",{"MARKET_DATA_USAGE_RIGHTS_CONFIRMED":"false"}):
                self.assertEqual(y.summarize(snapshot,instant,lambda v:cal,root)["items"],[])
            with patch.object(y.company_venues,"collect",return_value=venues),patch.dict("os.environ",{"MARKET_DATA_USAGE_RIGHTS_CONFIRMED":"true"}):
                result=y.summarize(snapshot,instant,lambda v:cal,root)
                self.assertEqual(len(result["items"]),1)
                self.assertEqual(result["items"][0]["calendar_status"],y.replay_evidence.DAILY_SPECIAL_MATCH)
                self.assertFalse(result["items"][0]["qualified"])
                self.assertNotIn("permission_reference",str(result))
                self.assertEqual(y.summarize(snapshot,instant,lambda v:None,root)["items"],[])
                entry["sha256"]="b"*64;save()
                self.assertEqual(y.summarize(snapshot,instant,lambda v:cal,root)["items"],[])
                entry["sha256"]=sha256(raw).hexdigest();entry["symbol"]="OTHER";save()
                self.assertEqual(y.summarize(snapshot,instant,lambda v:cal,root)["items"],[])

    def test_no_future_or_malformed_data(self):
        with self.assertRaises(ValueError):
            y.parse_csv(b"Date,Open,High,Low,Close,Adj Close,Volume\n2026-12-10,100,101,99,100,100,10\n",date(2026,12,10))
        with self.assertRaises(ValueError):
            y.parse_csv(b"Date,Open,High,Low,Close,Adj Close,Volume\n2026-12-09,100,101,99,100,nan,10\n",date(2026,12,10))
