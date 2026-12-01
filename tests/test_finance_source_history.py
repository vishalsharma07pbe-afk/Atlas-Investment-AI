import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.finance_source_history import History
from scripts.finance_observation_spool import ObservationSpool, Rejected

KEY=bytes(range(32))
DATE=dt.date(2026,11,30)
def packet(start,count):
    return {"schema_version":5,"currency":"INR","entries":[
        {"id":"00000000-0000-4000-8000-"+str(i).zfill(12),"date":"2026-11-29","paise":15025,
         "kind":"Unclassified debit","method":"UPI","category":"Review","source":"Sanitized payment notice",
         "status":"Pending","confidence":"Reported","incomeCategory":None,"sourceAlias":None,"transferAlias":None}
        for i in range(start,start+count)]}

class HistoryTests(unittest.TestCase):
    def test_long_history_deduplication_and_tamper_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spool=ObservationSpool(root/"spool",KEY,"a"*64)
            h=History(root/"history",spool)
            self.assertEqual(h.append(packet(1,10000),DATE)["observations"],10000)
            self.assertEqual(h.append(packet(10001,1001),DATE)["observations"],11001)
            self.assertEqual(h.append(packet(1,1000),DATE)["added"],0)
            self.assertEqual(History(root/"history",spool).verify(DATE),{"segments":12,"observations":11001})
            original=h.head.read_bytes()
            conflict=packet(1,1);conflict["entries"][0]["paise"]=15026
            with self.assertRaises(Rejected):h.append(conflict,DATE)
            self.assertEqual(h.head.read_bytes(),original)
            wrong=ObservationSpool(root/"wrong",KEY,"b"*64)
            with self.assertRaises(Rejected):History(root/"history",wrong).verify(DATE)
            segment=h.path(1);data=segment.read_bytes()
            self.assertNotIn(b"15025",data)
            segment.write_bytes(data[:-1]+bytes([data[-1]^1]))
            with self.assertRaises(Rejected):h.verify(DATE)
            self.assertEqual(h.head.read_bytes(),original)
            segment.write_bytes(data)
            h.path(12).unlink()
            with self.assertRaises(Rejected):h.verify(DATE)

    def test_restart_after_segment_commit_before_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spool=ObservationSpool(root/"spool",KEY,"a"*64)
            h=History(root/"history",spool);h.append(packet(1,1),DATE)
            with patch.object(h,"write_head",side_effect=OSError("synthetic interruption")):
                with self.assertRaises(Rejected):h.append(packet(2,1),DATE)
            with self.assertRaises(Rejected):h.verify(DATE)
            recovered=History(root/"history",spool)
            self.assertEqual(recovered.append(packet(2,1),DATE),{"segments":2,"observations":2,"added":0})
            self.assertEqual(recovered.verify(DATE)["observations"],2)

if __name__=="__main__":unittest.main()
