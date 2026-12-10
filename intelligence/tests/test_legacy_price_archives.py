import json
import os
import unittest
from datetime import date
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from app import legacy_price_archives as legacy

KEY = "INE018I01017"
DAY = date(2022,11,22)
HEADER = "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,\n"


def archive(day=DAY, *, timestamp=None, duplicate=False, volume=10, symbol="MINDTREE", high=110, extra=False):
    name,_=legacy.names(day)
    timestamp=timestamp or f"{day.day:02d}-{legacy.MONTHS[day.month-1]}-{day.year}"
    row=f"{symbol},EQ,100,{high},95,101,101,99,{volume},1010,{timestamp},1,{KEY},\n"
    buffer=BytesIO()
    with ZipFile(buffer,"w") as z:
        z.writestr(name,HEADER+row+(row if duplicate else ""))
        if extra:z.writestr("extra.csv","")
    return buffer.getvalue()


class LegacyArchiveTests(unittest.TestCase):
    def test_exact_predecessor_raw_observation(self):
        self.assertTrue(legacy.valid_isin(KEY))
        self.assertFalse(legacy.valid_isin(KEY[:-1]+"8"))
        raw=archive()
        row=legacy.parse(raw,DAY,{KEY})[KEY]
        self.assertEqual(row["symbol"],"MINDTREE")
        self.assertEqual(row["basis"],"RAW_UNADJUSTED")
        self.assertEqual(row["close"],"101")
        self.assertEqual(row["archive_sha256"],sha256(raw).hexdigest())
        self.assertEqual(legacy.parse(raw,DAY,{"INE214T01019"}),{})
        self.assertEqual(legacy.parse(archive(volume=0),DAY,{KEY}),{})

    def test_reject_wrong_date_duplicate_price_and_post_suspension(self):
        for raw,code in [(archive(timestamp="21-NOV-2022"),"LEGACY_WRONG_SESSION"),
                         (archive(duplicate=True),"LEGACY_AMBIGUOUS_SERIES"),
                         (archive(high=90),"LEGACY_OHLC"),
                         (archive(extra=True),"LEGACY_ARCHIVE_ENTRY")]:
            with self.assertRaisesRegex(ValueError,code):
                legacy.parse(raw,DAY,{KEY})
        day=date(2022,11,23)
        with self.assertRaisesRegex(ValueError,"KNOWN_SUSPENDED_SECURITY_TRADE"):
            legacy.parse(archive(day),day,{KEY})

    def test_authorization_receipt_and_no_qualification(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)
            raw=archive()
            _,filename=legacy.names(DAY)
            (path/filename).write_bytes(raw)
            manifest={"methodology":legacy.VERSION,"authorization_attested":True,
                      "target_isins":[KEY,"INE214T01019"],
                      "archives":[{"date":DAY.isoformat(),"sha256":sha256(raw).hexdigest()}]}
            (path/"manifest.json").write_text(json.dumps(manifest))
            with patch.object(legacy,"permitted",return_value=False):
                with self.assertRaisesRegex(ValueError,"NOT_AUTHORIZED"):legacy.audit(path)
            with patch.object(legacy,"permitted",return_value=True):
                report=legacy.audit(path)
                self.assertFalse(report["qualified"])
                self.assertFalse(report["terminal_proceeds_verified"])
                self.assertEqual(report["securities"][0]["observations"],1)
                self.assertTrue(report["securities"][0]["last_scheduled_trade_observed"])
                self.assertEqual(report["securities"][1]["observations"],0)
                manifest["archives"][0]["sha256"]="0"*64
                (path/"manifest.json").write_text(json.dumps(manifest))
                with self.assertRaisesRegex(ValueError,"RECEIPT_MISMATCH"):legacy.audit(path)

    def test_modern_nse_and_bse_original_files_keep_venue_identity(self):
        day=date(2025,1,2);isin="INE002A01018"
        header="TradDt,BizDt,Sgmt,Src,FinInstrmTp,ISIN,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol\n"
        def raw(venue,series):
            content=(header+f"{day},{day},CM,{venue},STK,{isin},RELIANCE,{series},100,110,90,105,123\n").encode()
            if venue=="BSE":return content
            buf=BytesIO()
            with ZipFile(buf,"w") as z:z.writestr(legacy.names(day,venue)[0],content)
            return buf.getvalue()
        for venue,series in (("NSE","EQ"),("BSE","A")):
            payload=raw(venue,series)
            row=legacy.parse(payload,day,{isin},venue)[isin]
            self.assertEqual(row["exchange"],venue)
            self.assertEqual(row["basis"],"RAW_UNADJUSTED")
            self.assertEqual(row["close"],"105")
            with TemporaryDirectory() as folder,patch.object(legacy,"permitted",return_value=True):
                path=Path(folder)
                (path/legacy.names(day,venue)[1]).write_bytes(payload)
                (path/"manifest.json").write_text(json.dumps({"methodology":legacy.VERSION,
                    "authorization_attested":True,"exchange":venue,"target_isins":[isin],
                    "archives":[{"date":day.isoformat(),"sha256":sha256(payload).hexdigest()}]}))
                self.assertEqual(legacy.audit(path)["securities"][0]["exchange"],venue)
        with self.assertRaisesRegex(ValueError,"LEGACY_WRONG_SESSION"):
            legacy.parse(raw("BSE","A").replace(b",BSE,",b",NSE,"),day,{isin},"BSE")
