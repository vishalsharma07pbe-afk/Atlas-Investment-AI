from datetime import date
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from app import audited_capital as a
from app import nse_financial_filings as f

PERIOD = date(2026, 3, 31)
TODAY = date(2026, 12, 2)
COMPANY = "Example Limited"
URL = "https://nsearchives.nseindia.in/annual_reports/AR_12345_EXAMPLE_2025_2026_A_24686383_26082026183424.pdf"

AUDIT = """
Independent Auditor’s Report       Other matters
To The Members of Example Limited
Report on the Audit of the Consolidated Financial
Statements
at March 31, 2026, and for the year then ended
This gives a true and fair view.
Basis for Opinion
"""
DATES="Particulars   March 31, 2026   March 31, 2025\n"
BALANCE="Consolidated Balance Sheet\n"+DATES+"(a) Equity Share Capital   13   10.00   9.99\n"
CAPITAL = DATES+"""
Note 13 : Equity Share Capital
Issued, Subscribed and Paid-up Share Capital
Equity Shares of ₹10 each   10000000   10.00   9990000   9.99
Reconciliation of equity shares outstanding
Outstanding at the beginning of the year   9990000   9.99   9990000   9.99
Add: Shares allotted pursuant to exercise of Employee Stock Option   10000   0.01   -   -
Outstanding at the end of the year   10000000   10.00   9990000   9.99
"""
EPS = DATES+"""
Note 36 : Earnings Per Share
Profit Attributable to Owners of the Company   ₹ in Crores   17.00   16.00
Weighted Average Number of Equity Shares for Basic EPS (a)   No.   9995000   9990000
Effect of Potential Ordinary Shares on Outstanding Employee Stock Options (b)   No.   12000   1000
Weighted Average Number of Ordinary Shares in Computing Diluted Earnings per Share   No.   10007000   9991000
Basic Earnings per Share   ₹   17.01   16.02
Diluted Earnings per Share   ₹   16.99   16.01
Note 37 : Share Based Payments
Example Limited (EL)
Method of Settlement   Through allotment of one equity share for each option granted
"""
OPTIONS = DATES+"""
Note 37 : Share Based Payments (Contd.)
Outstanding at the beginning of the year   50000   30.00   40000   30.00
Granted during the year   5000   30.00   10000   30.00
Lapsed/Forfeited during the year   3000   30.00   -   -
Exercised during the year   10000   30.00   -   -
Expired during the year   2000   30.00   -   -
Outstanding at the end of the year   40000   30.00   50000   30.00
"""

MILLION_HEADER = "All amounts are in millions of ₹ unless otherwise stated\n31 March 2026\n31 March 2025\n"
LINEAR_PAGES = [
    AUDIT.replace("       Other matters", "").replace("at March 31, 2026","as at 31 March 2026"),
    MILLION_HEADER+"CONSOLIDATED BALANCE SHEET\nEquity share capital 13A  100.00  99.90\n",
    MILLION_HEADER+"""13A SHARE CAPITAL
Issued, subscribed and fully paid up
10,000,000 equity shares (31 March 2025: 9,990,000 equity
shares) of ₹ 10 each, fully paid-up
100.00   99.90
Equity shares as at the beginning of the year  9,990,000  99.90  9,990,000  99.90
Add: Exercise of share option during the year  10,000  0.10  -  -
Equity shares as at the end of the year  10,000,000  100.00  9,990,000  99.90
The Holding Company’s Employee Stock Option Plan is given in note 26.
""",
    """26 SHARE BASED PAYMENTS
All options granted under the Schemes are equity settled. Each option entitles
the holder thereof to apply for and be allotted equity shares of ₹ 10 each of the Holding Company.
Options granted during the year  10,000  -  -  10,000  30.00
Options outstanding at 01 April 2025  50,000  -  -  50,000  30.00
Options granted during the year  5,000  -  -  5,000  30.00
""",
    """Particulars Performance vested Time vested Exit linked Total Weighted
average exercise price
Options forfeited/lapsed/expired during the
year (5,000) - - (5,000) 30.00
Options exercised during the year (10,000) - - (10,000) 30.00
Options outstanding at 31 March 2026 40,000 - - 40,000 30.00
""",
    MILLION_HEADER+"""31 EARNINGS PER EQUITY SHARE (EPS)
i. Profit attributable to equity shareholders for basic/diluted earnings per share  170.00  160.00
ii. Weighted average number of equity shares for basic earnings per
share (in nos.)  9,995,000  9,990,000
iii. Effect of share options during the year (in nos.)  12,000  1,000
iv. Weighted average number of equity shares for diluted earnings per
share (in nos.)  10,007,000  9,991,000
Basic earning per equity share of ₹ 10 each (₹)  17.01  16.02
Diluted earning per equity share of ₹ 10 each (₹)  16.99  16.01
""",
]


def extract_pages(pages, *, layout=True):
    pdf = SimpleNamespace(is_encrypted=False, pages=[
        SimpleNamespace(extract_text=lambda extraction_mode=None, page=page: page if layout or not extraction_mode else "")
        for page in pages])
    with patch("pypdf.PdfReader", return_value=pdf):
        return a.extract(b"%PDF-test", COMPANY, PERIOD)


class AuditedCapitalTests(unittest.TestCase):
    def test_linear_text_reconciles_explicit_million_units_and_parent_total(self):
        outcome = extract_pages(LINEAR_PAGES,layout=False)
        self.assertEqual(outcome["diluted_weighted_average_shares"],10007000)
        self.assertEqual(outcome["fiscal_close_parent_options_full_conversion"],10040000)
        self.assertEqual(outcome["paid_up_capital_cr"],10.0)
        self.assertEqual(outcome["attributable_profit_cr"],17.0)
        self.assertFalse(outcome["qualified"])

    def test_linear_report_rejects_wrong_units_modified_opinion_and_standalone_eps(self):
        for i,old,new in ((0,"true and fair view","qualified opinion"),
                          (1,"in millions","in crores"),
                          (4,"40,000 30.00","41,000 30.00")):
            changed = list(LINEAR_PAGES)
            changed[i] = changed[i].replace(old,new)
            self.assertNotEqual(changed,LINEAR_PAGES)
            with self.assertRaises(ValueError):
                extract_pages(changed,layout=False)
        with self.assertRaisesRegex(ValueError,"AUDITED_REPORT_EPS_REQUIRED"):
            extract_pages([*LINEAR_PAGES[:-1],AUDIT.replace("Consolidated","Standalone"),LINEAR_PAGES[-1]],layout=False)

    def test_separates_audited_eps_denominator_from_fiscal_close_capital(self):
        result = a.extract_notes(AUDIT,BALANCE,CAPITAL,EPS,OPTIONS,COMPANY,PERIOD)
        self.assertEqual(result["diluted_weighted_average_shares"],10007000)
        self.assertEqual(result["fiscal_close_outstanding_shares"],10000000)
        self.assertEqual(result["fiscal_close_parent_options_full_conversion"],10040000)
        self.assertFalse(result["qualified"])

    def test_pdf_selects_parent_option_note_separate_from_eps(self):
        earnings, terms = EPS.split("Note 37", 1)
        pages = [AUDIT, BALANCE, CAPITAL, earnings, "Note 37" + terms,
                 "Note 37 : Share Based Payments (Contd.)\nFurther information about the plan.", OPTIONS]

        receipt = extract_pages(pages)
        self.assertEqual(receipt["fiscal_close_parent_options_full_conversion"], 10040000)
        self.assertEqual(receipt["document_pages"]["parent_options"], 7)
        for conflicting in (OPTIONS.replace("Note 37", "Note 38"),
                            AUDIT.replace("Consolidated", "Standalone") + "\n" + OPTIONS):
            with self.assertRaisesRegex(ValueError, "AUDITED_REPORT_PARENT_OPTIONS_REQUIRED"):
                extract_pages([*pages[:-1], conflicting])
        with self.assertRaisesRegex(ValueError, "AUDITED_REPORT_PARENT_OPTIONS_REQUIRED"):
            extract_pages([*pages[:-1], "A different section", OPTIONS])
        with self.assertRaisesRegex(ValueError, "AUDITED_NOTE_AMBIGUOUS"):
            extract_pages([*pages, OPTIONS])
        subsidiary = OPTIONS.replace("(Contd.)", "(Contd.)\nExample Subsidiary Limited (ESL)")
        receipt = extract_pages([*pages, subsidiary])
        self.assertEqual(receipt["document_pages"]["parent_options"], 7)
        # A subsidiary table with the same numbers still cannot supply parent capital.
        with self.assertRaisesRegex(ValueError, "AUDITED_REPORT_PARENT_OPTIONS_REQUIRED"):
            extract_pages([*pages[:-1], subsidiary])

    def test_pdf_worker_reports_only_a_fixed_failure_code(self):
        with self.assertRaisesRegex(ValueError, "^AUDITED_REPORT_BYTES$"):
            a.parse_pdf(b"invalid test bytes", COMPANY, PERIOD)
        result = SimpleNamespace(returncode=0, stdout=b'{"error":"UNRECOGNIZED"}')
        with patch.object(a.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(ValueError, "^AUDITED_REPORT_EXTRACTION_FAILED$"):
                a.parse_pdf(b"%PDF-test", COMPANY, PERIOD)

    def test_rejects_wrong_scope_period_or_inconsistent_share_arithmetic(self):
        for pages in (
            (AUDIT.replace("true and fair view","qualified opinion"),BALANCE,CAPITAL,EPS,OPTIONS),
            (AUDIT,BALANCE.replace("Consolidated","Standalone"),CAPITAL,EPS,OPTIONS),
            (AUDIT,BALANCE,CAPITAL,EPS.replace("March 31, 2026","March 31, 2024"),OPTIONS),
            (AUDIT,BALANCE,CAPITAL,EPS.replace("10007000","10008000"),OPTIONS),
            (AUDIT,BALANCE,CAPITAL,EPS,OPTIONS.replace("40000   30.00   50000","41000   30.00   50000")),
        ):
            with self.assertRaises(ValueError):
                a.extract_notes(*pages,COMPANY,PERIOD)

    def test_index_requires_exact_issuer_year_and_unique_latest_document(self):
        row={"companyName":COMPANY,"fromYr":"2025","toYr":"2026","fileName":URL,"broadcast_dttm":"26-AUG-2026 18:34:24"}
        self.assertEqual(a.select_index(json.dumps({"data":[row]}),"EXAMPLE",PERIOD,TODAY),(URL,COMPANY))
        for changed in ({**row,"fileName":URL.replace("EXAMPLE","OTHER")},
                        {**row,"fileName":URL+"?x=1"},
                        {**row,"broadcast_dttm":"26-AUG-2027 18:34:24"},
                        {**row,"companyName":"Different Limited"}):
            with self.assertRaises(ValueError):
                a.select_index(json.dumps({"data":[row,changed]}),"EXAMPLE",PERIOD,TODAY)

    def test_shared_scheduler_respects_public_identity_interval_and_annual_revision(self):
        now=datetime(2026,12,2,5,tzinfo=timezone.utc)
        isin="INE002A01018"
        annual_url="https://nsearchives.nseindia.in/corporate/ixbrl/INTEGRATED_FILING_INDAS_123_16052026144736_iXBRL_WEB.html"
        annual={"isin":isin,"period":PERIOD.isoformat(),"scope":"CONSOLIDATED","units":"INR_CRORE",
                "source_url":annual_url,"source_sha256":"a"*64,"acquisition_method":f.ANNUAL_ARCHIVE_METHOD,
                "year_to_date_start":"2025-04-01","year_to_date_audit_status":"Audited",
                "cash_flow_ytd":{"period_basis":"FULL_FISCAL_YEAR","component_sign_basis":"AS_REPORTED","operating_cash_flow_cr":10},
                "year_to_date":{"owners_profit":17},
                "reported_share_inputs":{k:{"year_to_date":v} for k,v in (
                    ("face_value_inr",10),("paid_up_equity_capital_cr",10),("basic_eps_continuing_inr",17.01),
                    ("diluted_eps_continuing_inr",16.99))}}
        earnings, terms = EPS.split("Note 37", 1)
        note={**extract_pages([AUDIT,BALANCE,CAPITAL,earnings,"Note 37"+terms,OPTIONS]),
              "source_url":URL,"source_sha256":"b"*64,"index_sha256":"c"*64}
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"research.sqlite");db.row_factory=sqlite3.Row;return db
            with connect() as db:
                f._table(db)
                db.execute("INSERT INTO nse_annual_financial_filings VALUES(?,?,?,?,?,'AVAILABLE',?)",
                    (isin,PERIOD.isoformat(),annual_url,(now-timedelta(hours=1)).isoformat(),now.isoformat(),json.dumps(annual)))
            watch={"exchange":"NSE","isin":isin,"symbol":"EXAMPLE","as_of":"2026-12-01"}
            public={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","sections":[
                {"section":"NSE","status":"READY","result":{"horizons":{"LONG_TERM":{"candidates":[watch]}}}}]}
            with (patch.object(f,"permitted",return_value=True), patch.object(f,"index_permitted",return_value=True),
                  patch.object(f,"annual_manifest",return_value={isin:(PERIOD,annual_url)}),
                  patch.object(a,"collect",return_value={isin:[{"exchange":"NSE","symbol":"EXAMPLE","as_of":"2026-12-01"}]})):
                calls=[]
                def load(symbol,period,today):
                    calls.append((symbol,period,today))
                    return note
                self.assertEqual(a.refresh({**public,"scope":"OWNER_LOCAL"},connect,now,load),(False,False))
                self.assertEqual(a.refresh(public,connect,now,load),(True,True))
                self.assertEqual(a.refresh(public,connect,now+timedelta(hours=1),load),(False,False))
                self.assertEqual(calls,[("EXAMPLE",PERIOD,TODAY)])
                f.attach(public,connect,now)
                observation=watch["independent_annual_financial_evidence"]["audited_share_observation"]
                self.assertEqual(observation["fiscal_close_parent_options_full_conversion"],10040000)
                self.assertFalse(observation["qualified"])
                with connect() as db:
                    row=a.cached(db,now)[isin]
                    self.assertEqual(row["annual_hash"],annual["source_sha256"])
                    self.assertEqual(json.loads(row["payload"])["annual_source_sha256"],annual["source_sha256"])
                    db.execute("UPDATE nse_annual_financial_filings SET payload=?",
                        (json.dumps({**annual,"source_sha256":"d"*64,"year_to_date":{"owners_profit":18}}),))
                f.attach(public,connect,now+timedelta(hours=2))
                self.assertNotIn("audited_share_observation",watch["independent_annual_financial_evidence"])
                self.assertEqual(a.refresh(public,connect,now+timedelta(hours=2),load),(True,False))
                with connect() as db:
                    self.assertNotIn(isin,a.cached(db,now+timedelta(hours=2)))
                    conflict={**annual,"source_sha256":"e"*64,"year_to_date":{"owners_profit":0,"net_profit":17}}
                    db.execute("UPDATE nse_annual_financial_filings SET payload=?",(json.dumps(conflict),))
                then=now+timedelta(hours=4)
                self.assertEqual(a.refresh(public,connect,then,load),(True,False))
                with connect() as db:
                    self.assertNotIn(isin,a.cached(db,then))
                    self.assertEqual(a.cached(db,then,include_conflicts=True)[isin]["reason"],a.OWNER_PROFIT_CONFLICT)
                f.attach(public,connect,then)
                attached=watch["independent_annual_financial_evidence"]
                self.assertNotIn("audited_share_observation",attached)
                self.assertEqual(attached["audited_share_research"]["attributable_profit_cr"],17)
                self.assertFalse(a.agrees_with_annual(attached["audited_share_research"],attached))

    def test_audited_capital_watch_priority_preserves_background_progress(self):
        instant=datetime(2026,12,2,5,tzinfo=timezone.utc)
        identities=["INE001A01010","INE002A01018","INE009A01021","INE242A01010"]
        symbols={isin:"TEST"+str(i) for i,isin in enumerate(identities)}
        annual_url="https://nsearchives.nseindia.in/corporate/ixbrl/INTEGRATED_FILING_INDAS_123_16052026144736_iXBRL_WEB.html"
        base={"period":PERIOD.isoformat(),"scope":"CONSOLIDATED","units":"INR_CRORE",
              "source_url":annual_url,"source_sha256":"a"*64,"acquisition_method":f.ANNUAL_ARCHIVE_METHOD,
              "year_to_date_start":"2025-04-01","year_to_date_audit_status":"Audited",
              "cash_flow_ytd":{"period_basis":"FULL_FISCAL_YEAR","component_sign_basis":"AS_REPORTED","operating_cash_flow_cr":10}}
        with tempfile.TemporaryDirectory() as folder:
            def connect():
                db=sqlite3.connect(Path(folder)/"research.sqlite");db.row_factory=sqlite3.Row;return db
            with connect() as db:
                f._table(db)
                for isin in identities:
                    db.execute("INSERT INTO nse_annual_financial_filings VALUES(?,?,?,?,?,'AVAILABLE',?)",
                        (isin,PERIOD.isoformat(),annual_url,(instant-timedelta(hours=1)).isoformat(),
                         instant.isoformat(),json.dumps({**base,"isin":isin})))
            public={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY"}
            calls=[]
            def fail(symbol,*_):
                calls.append(symbol);raise ValueError("AUDITED_REPORT_EXTRACTION_FAILED")
            with patch.object(f,"index_permitted",return_value=True), \
                 patch.object(a,"collect",return_value={i:[{"exchange":"NSE","symbol":s,"as_of":"2026-12-01"}] for i,s in symbols.items()}), \
                 patch.object(f,"identify_priority",return_value=[({},i) for i in identities[1:]]):
                for step in range(4):
                    self.assertEqual(a.refresh(public,connect,instant+timedelta(hours=2*step),fail),(True,False))
                self.assertEqual(calls,[symbols[i] for i in (identities[1],identities[2],identities[0],identities[3])])
