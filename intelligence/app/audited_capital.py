"""Exact share observations in a supported consolidated annual-report layout."""

from contextlib import closing
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
import io
import json
import re
import subprocess
import sys
import time

import httpx

from .nse_pledge_filings import ARCHIVE_HOSTS, fetch
from .company_venues import collect

INDEX = "https://www.nseindia.in/api/annual-reports"
MAX_PDF_BYTES = 32_000_000
MAX_PAGES = 500
VERSION = "AUDITED-CAPITAL-NOTES-1"
STATUS = "RECONCILED_AUDITED_HISTORICAL_SHARE_NOTES"
OWNER_PROFIT_CONFLICT = "AUDITED_OWNER_PROFIT_CONFLICT"
OPTION_HEADING = re.compile(r"^[ \t]*Note (\d+)[ \t]*:[ \t]*Share Based Payments([ \t]+\(Contd\.\))?[ \t]*$", re.M|re.I)
PLAN_ISSUER_HEADING = re.compile(r"^[ \t]*(?P<issuer>[A-Za-z0-9.,&() -]{2,156} (?:Limited|Ltd\.?|LLP|Inc\.?|Corp\.?|PLC))"
                                 r"(?:[ \t]+\([^\n()]{1,36}\))?[ \t]*$", re.M|re.I)
PDF_FAILURES = frozenset({
    "AUDITED_REPORT_BYTES", "AUDITED_REPORT_PAGES", "AUDITED_REPORT_TEXT_LIMIT",
    "AUDITED_REPORT_SCOPE", "AUDITED_REPORT_MODIFIED_OPINION", "AUDITED_REPORT_PAGE_ORDER",
    "AUDITED_REPORT_AUDITOR_REQUIRED", "AUDITED_REPORT_BALANCE_REQUIRED", "AUDITED_REPORT_CAPITAL_REQUIRED",
    "AUDITED_REPORT_EPS_REQUIRED", "AUDITED_REPORT_PARENT_OPTIONS_REQUIRED",
    "AUDITED_NOTE_AMBIGUOUS", "AUDITED_NOTE_LAYOUT", "AUDITED_NOTE_PERIOD", "AUDITED_NOTE_CAPITAL",
    "AUDITED_NOTE_SHARE_COUNT", "AUDITED_NOTE_AMOUNT", "AUDITED_NOTE_UNIT",
    "AUDITED_NOTE_CAPITAL_RECONCILIATION", "AUDITED_NOTE_EPS_RECONCILIATION",
    "AUDITED_NOTE_PARENT_OPTIONS", "AUDITED_NOTE_OPTION_RECONCILIATION",
})
REPORT_MILLIONS = re.compile(r"\ball amounts are in millions of [₹`] unless otherwise stated\b", re.I)
REPORT_NUMBER = r"(?:\(?[0-9][0-9,]*(?:\.[0-9]{1,4})?\)?|[-–—])"
NOTICE = ("Audited fiscal-year EPS denominator and disclosed parent capital. The share count used for EPS is a weighted "
          "average. Fiscal-close options reflect the disclosed parent plan only. A complete current diluted valuation "
          "denominator and financing treatment require additional reconciled evidence.")


def archive_url(url, symbol, period):
    if not isinstance(url, str) or len(url) > 300:
        return False
    p = urlsplit(url)
    name = re.escape(symbol)
    years = f"{period.year-1}_{period.year}"
    return bool(p.scheme == "https" and p.netloc in ARCHIVE_HOSTS and not p.query and not p.fragment
                and re.fullmatch(rf"/annual_reports/AR_[0-9]+_{name}_{years}_A_(?:[0-9]+_)?[0-9]{{14}}\.pdf", p.path))


def select_index(raw, symbol, period, today):
    value = json.loads(raw)
    rows = value.get("data") if isinstance(value, dict) else None
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
        raise ValueError("AUDITED_REPORT_INDEX_SCHEMA")
    candidates = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("AUDITED_REPORT_INDEX_SCHEMA")
        if row.get("fromYr") != str(period.year-1) or row.get("toYr") != str(period.year):
            continue
        company, url = row.get("companyName"), row.get("fileName")
        stamp = datetime.strptime(row["broadcast_dttm"], "%d-%b-%Y %H:%M:%S")
        if (not archive_url(url, symbol, period) or not isinstance(company,str)
                or not re.fullmatch(r"[A-Za-z0-9.,&() -]{2,160}", company)
                or not period <= stamp.date() <= today):
            raise ValueError("AUDITED_REPORT_INDEX_SCOPE")
        candidates.append((stamp, url, company))
    if not candidates:
        raise ValueError("AUDITED_REPORT_INDEX_MISSING")
    latest = max(c[0] for c in candidates)
    match = {(u,n) for s,u,n in candidates if s==latest}
    if len(match) != 1 or len({n.casefold() for _,_,n in candidates})!=1:
        raise ValueError("AUDITED_REPORT_INDEX_REVISION")
    return next(iter(match))


def _one(values, missing="AUDITED_NOTE_AMBIGUOUS"):
    if not values:
        raise ValueError(missing)
    if len(values) != 1:
        raise ValueError("AUDITED_NOTE_AMBIGUOUS")
    return values[0]


def _note(page, title):
    return bool(re.search(r"^\s*Note \d+\s*:\s*"+title+r"\s*$", page, re.M|re.I))


def _cells(line):
    return re.split(r" {2,}", line.strip())


def _columns(page, label, width):
    return _one([cells[1:] for line in page.splitlines() if (cells:=_cells(line))
                 and len(cells)==width+1 and re.fullmatch(label,cells[0],re.I)])


def _count(value):
    if value in ("-", "–", "—"):
        return 0
    if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3})",value):
        raise ValueError("AUDITED_NOTE_SHARE_COUNT")
    count=int(value.replace(",",""))
    if count>10**13:
        raise ValueError("AUDITED_NOTE_SHARE_COUNT")
    return count


def _amount(value):
    if not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,4})?",value):
        raise ValueError("AUDITED_NOTE_AMOUNT")
    return Decimal(value)


def _period_header(page, period):
    def label(year):
        return f"March 31, {year}"
    if not any(any(label(period.year) in a and label(period.year-1) in b
                   for a,b in zip(cells,cells[1:]))
               for line in page.splitlines() if (cells:=_cells(line))):
        raise ValueError("AUDITED_NOTE_PERIOD")


def _audit(page, company, period):
    # In multi-column reports the opinion belongs to the auditor's left column.
    left = " ".join(_cells(line)[0] for line in page.splitlines()).replace("’","'")
    left = " ".join(left.split())
    if not all(label.casefold() in left.casefold() for label in (
            "Independent Auditor's Report", "Report on the Audit of the Consolidated Financial Statements",
            f"To The Members of {company}", f"March 31, {period.year}",
            "true and fair view", "Basis for Opinion")):
        raise ValueError("AUDITED_REPORT_SCOPE")
    if re.search(r"\b(?:qualified opinion|adverse opinion|disclaimer of opinion|except for)\b",left,re.I):
        raise ValueError("AUDITED_REPORT_MODIFIED_OPINION")


def _option_section(page):
    headings = list(OPTION_HEADING.finditer(page))
    if not headings:
        return None
    heading = _one(headings)
    body = re.split(r"^[ \t]*Note \d+[ \t]*:", page[heading.end():], maxsplit=1, flags=re.M|re.I)[0]
    return heading[1], bool(heading[2]), body


def _parent_heading(body, company):
    return re.search(rf"^[ \t]*{re.escape(company)}[ \t]*\([^\n]+\)[ \t]*$", body, re.M|re.I)


def _parent_option_body(note, company):
    body = note[2]
    if not note[1] and (heading := _parent_heading(body, company)):
        body = body[heading.end():]
    # A single consolidated numbered note can then describe different issuers'
    # plans. Parent evidence ends at the first distinct issuer heading.
    other = next((heading for heading in PLAN_ISSUER_HEADING.finditer(body)
                  if heading["issuer"].casefold() != company.casefold()), None)
    return (body[:other.start()], True) if other else (body, False)


def _parent_option_terms(note, company):
    return (note is not None and not note[1] and _parent_heading(note[2], company)
            and "Through allotment of one equity share for each option granted" in _parent_option_body(note, company)[0])


def extract_notes(audit, balance, capital, eps, options, company, period, *, option_origin=None):
    _audit(audit, company, period)
    if not _note(capital,"Equity Share Capital") or not _note(eps,"Earnings Per Share"):
        raise ValueError("AUDITED_NOTE_LAYOUT")
    if not re.search(r"^\s*Consolidated Balance Sheet\s*$",balance,re.M|re.I):
        raise ValueError("AUDITED_REPORT_SCOPE")
    for page in (balance, capital, eps, options):
        _period_header(page, period)
    note_no=re.search(r"^\s*Note (\d+)\s*:\s*Equity Share Capital\s*$",capital,re.M|re.I)[1]
    balance_capital = _columns(balance,r"\(a\) Equity Share Capital",3)
    section = re.split(r"Issued, Subscribed and Paid-up Share Capital",capital,flags=re.I)
    if len(section)!=2:
        raise ValueError("AUDITED_NOTE_CAPITAL")
    paid = section[1].split("Reconciliation of equity shares outstanding",1)[0]
    equity = _one([_cells(line) for line in paid.splitlines() if re.fullmatch(r"Equity Shares of ₹[0-9]+ each",_cells(line)[0],re.I)])
    face = _amount(re.search(r"₹([0-9]+)",equity[0])[1])
    if len(equity)!=5 or face<=0:
        raise ValueError("AUDITED_NOTE_CAPITAL")
    closing, previous = _count(equity[1]), _count(equity[3])
    opening_row = _columns(capital,"Outstanding at the beginning of the year",4)
    closing_row = _columns(capital,"Outstanding at the end of the year",4)
    allotted = _columns(capital,"Add: Shares allotted pursuant to exercise of Employee Stock Option",4)
    if (not closing or _count(opening_row[0]) != previous or _count(closing_row[0])!=closing
            or closing!=previous+_count(allotted[0]) or balance_capital[0]!=note_no
            or _amount(balance_capital[1])!=_amount(equity[2])
            or abs(_amount(equity[2])-Decimal(closing)*face/10_000_000)>Decimal("0.01")):
        raise ValueError("AUDITED_NOTE_CAPITAL_RECONCILIATION")

    def eps_row(label, unit):
        row = _columns(eps,label,3)
        if row[0]!=unit:
            raise ValueError("AUDITED_NOTE_UNIT")
        return row[1:]
    basic = eps_row(r"Weighted Average Number of Equity Shares for Basic EPS \(a\)","No.")
    dilution = eps_row(r"Effect of Potential Ordinary Shares on Outstanding Employee Stock Options \(b\)","No.")
    diluted = eps_row(r"Weighted Average Number of Ordinary Shares in Computing Diluted Earnings per Share","No.")
    profit = eps_row("Profit Attributable to Owners of the Company","₹ in Crores")
    eps_values = [eps_row(k+" Earnings per Share","₹") for k in ("Basic","Diluted")]
    for i in range(2):
        b,d = _count(basic[i]),_count(diluted[i])
        if not b or d!=b+_count(dilution[i]):
            raise ValueError("AUDITED_NOTE_EPS_RECONCILIATION")
        for shares, values in zip((b,d),eps_values):
            calculated = _amount(profit[i])*10_000_000/shares
            if abs(calculated-_amount(values[i]))>Decimal("0.0055"):
                raise ValueError("AUDITED_NOTE_EPS_RECONCILIATION")

    terms = _option_section(option_origin if option_origin is not None else eps)
    movements = _option_section(options)
    if not _parent_option_terms(terms, company) or not movements or movements[0]!=terms[0]:
        raise ValueError("AUDITED_NOTE_PARENT_OPTIONS")
    parent_rows, _ = _parent_option_body(movements,company)
    def option(label):
        return _count(_columns(parent_rows,label,4)[0])
    opening_options = option("Outstanding at the beginning of the year")
    options_close = option("Outstanding at the end of the year")
    exercised = option("Exercised during the year")
    if (closing-previous!=exercised or opening_options+option("Granted during the year")
            -option("Lapsed/Forfeited during the year")-exercised-option("Expired during the year")!=options_close):
        raise ValueError("AUDITED_NOTE_OPTION_RECONCILIATION")
    return _receipt(period, closing, options_close, face, _amount(equity[2]), _amount(profit[0]),
                    _count(basic[0]), _count(diluted[0]), _amount(eps_values[0][0]), _amount(eps_values[1][0]))


def _receipt(period, closing, options, face, paid, profit, basic, diluted, basic_eps, diluted_eps):
    return {"status":STATUS,"methodology":VERSION,"period":period.isoformat(),"scope":"CONSOLIDATED",
            "basic_weighted_average_shares":basic,"diluted_weighted_average_shares":diluted,
            "fiscal_close_outstanding_shares":closing,"disclosed_parent_options":options,
            "fiscal_close_parent_options_full_conversion":closing+options,"face_value_inr":float(face),
            "paid_up_capital_cr":float(paid),"attributable_profit_cr":float(profit),
            "basic_eps_inr":float(basic_eps),"diluted_eps_inr":float(diluted_eps),"qualified":False,"notice":NOTICE}


def _report_row(page, label, width):
    cells = r"[ \t]+".join(f"({REPORT_NUMBER})" for _ in range(width))
    return _one(re.findall(rf"^[ \t]*{label}[ \t\r\n]+{cells}[ \t]*$", page, re.M|re.I))


def _report_amount(value):
    integer = value.split(".")[0]
    _count(integer)
    return _amount(value.replace(",", ""))


def _extract_million_statement(audit, pages, company, period, audit_page):
    """Read numbered consolidated statements whose PDF exposes linear text only."""
    end = f"31 March {period.year}"
    prior = f"31 March {period.year-1}"
    opinion = _one(re.findall(r"^[ \t]*INDEPENDENT AUDITOR['’]S REPORT[ \t]*\n(.*?)\bBASIS FOR OPINION\b",
                             audit, re.M|re.I|re.S), "AUDITED_REPORT_AUDITOR_REQUIRED")
    bound = " ".join(opinion.split())
    if (not re.search(rf"^To the Members of {re.escape(company)}(?:\s*\(|\s+Report on)", bound, re.I)
            or not all(label.casefold() in bound.casefold() for label in (
                "Report on the Audit of the Consolidated Financial Statements", f"as at {end}", "true and fair view"))):
        raise ValueError("AUDITED_REPORT_SCOPE")
    if re.search(r"\b(?:qualified opinion|adverse opinion|disclaimer of opinion|except for)\b", bound, re.I):
        raise ValueError("AUDITED_REPORT_MODIFIED_OPINION")

    def page_with(heading, reason):
        return _one([(i,text,match) for i,text in pages.items()
                     for match in re.finditer(rf"^[ \t]*{heading}[ \t]*$", text, re.M|re.I)], reason)

    balance_no,balance,_ = page_with("CONSOLIDATED BALANCE SHEET", "AUDITED_REPORT_BALANCE_REQUIRED")
    capital_no,capital,capital_heading = page_with(r"(\d+[A-Z]?) SHARE CAPITAL", "AUDITED_REPORT_CAPITAL_REQUIRED")
    eps_no,eps,eps_heading = page_with(r"\d+ EARNINGS PER EQUITY SHARE \(EPS\)", "AUDITED_REPORT_EPS_REQUIRED")
    if not audit_page < balance_no < capital_no < eps_no:
        raise ValueError("AUDITED_REPORT_PAGE_ORDER")
    for page in (balance,capital,eps):
        if not REPORT_MILLIONS.search(page) or not re.search(rf"{end}.*?{prior}",page,re.I|re.S):
            raise ValueError("AUDITED_NOTE_UNIT")

    capital = capital[capital_heading.end():]
    issued = _one(re.findall(rf"^[ \t]*Issued, subscribed and fully paid up\s+({REPORT_NUMBER}) equity shares\s*"
                             rf"\({prior}:\s*({REPORT_NUMBER}) equity\s+shares\) of [₹`]\s*(\d+) each, fully paid-up"
                             rf"\s+({REPORT_NUMBER})[ \t]+({REPORT_NUMBER})[ \t]*$",capital,re.M|re.I))
    close,opening,face = _count(issued[0]),_count(issued[1]),_amount(issued[2])
    paid = tuple(_report_amount(v) for v in issued[3:])
    balance_amounts = _report_row(balance, rf"Equity share capital[ \t]+{capital_heading[1]}", 2)
    opened = _report_row(capital, "Equity shares as at the beginning of the year", 4)
    allotted = _report_row(capital, "Add: Exercise of share option during the year", 4)
    closed = _report_row(capital, "Equity shares as at the end of the year", 4)
    if (not close or not opening or not face or paid != tuple(_report_amount(v) for v in balance_amounts)
            or (_count(closed[0]),_count(closed[2]),_count(opened[0])) != (close,opening,opening)):
        raise ValueError("AUDITED_NOTE_CAPITAL_RECONCILIATION")
    for i in (0,2):
        count = _count(closed[i])
        if (_count(opened[i])+_count(allotted[i])!=count or paid[i//2]!=_report_amount(closed[i+1])
                or abs(Decimal(count)*face/1_000_000-paid[i//2])>Decimal("0.00501")):
            raise ValueError("AUDITED_NOTE_CAPITAL_RECONCILIATION")

    eps = eps[eps_heading.end():]
    profit = tuple(_report_amount(v) for v in _report_row(eps,
        r"i\.\s+Profit attributable to equity shareholders for basic/diluted earnings per\s+share", 2))
    basic = tuple(_count(v) for v in _report_row(eps,
        r"ii\.\s+Weighted average number of equity shares for basic earnings per\s+share \(in nos\.\)", 2))
    dilution = tuple(_count(v) for v in _report_row(eps, r"iii\.\s+Effect of share options during the year \(in nos\.\)", 2))
    diluted = tuple(_count(v) for v in _report_row(eps,
        r"iv\.\s+Weighted average number of equity shares for diluted earnings per\s+share \(in nos\.\)", 2))
    eps_values = [tuple(_report_amount(v) for v in _report_row(eps,
        rf"{kind} earning per equity share of [₹`]\s*{int(face)} each \([₹`]\)", 2)) for kind in ("Basic","Diluted")]
    for i in range(2):
        if (not basic[i] or basic[i]+dilution[i]!=diluted[i]
                or any(abs(profit[i]*1_000_000/shares-values[i])>Decimal("0.0055")
                       for shares,values in zip((basic[i],diluted[i]),eps_values))):
            raise ValueError("AUDITED_NOTE_EPS_RECONCILIATION")

    option_note = _one(re.findall(r"Holding Company.s Employee Stock Option Plan.*?given in\s+note (\d+)\.",
                                  capital,re.I|re.S), "AUDITED_NOTE_PARENT_OPTIONS")
    options_no,options,options_heading = page_with(rf"{option_note} SHARE BASED PAYMENTS", "AUDITED_REPORT_PARENT_OPTIONS_REQUIRED")
    continuation = pages.get(options_no+1, "")
    options = options[options_heading.end():]
    if (not capital_no < options_no < options_no+1 < eps_no or not re.search(
            rf"All options granted under the Schemes are equity settled.*?Each option entitles\s+the holder thereof to apply for and be allotted equity shares of [₹`]\s*{int(face)} each of the Holding Company",
            options,re.I|re.S)):
        raise ValueError("AUDITED_NOTE_PARENT_OPTIONS")
    opening_label = rf"Options outstanding at 01 April {period.year-1}"
    opened_options = _count(_report_row(options,opening_label,5)[3])
    opening_row = re.search(rf"^[ \t]*{opening_label}\b",options,re.M|re.I)
    granted = _count(_report_row(options[opening_row.end():], "Options granted during the year", 5)[3])
    if not re.search(r"\bExit linked\s+Total\s+Weighted\s+average\s+exercise price",continuation,re.I):
        raise ValueError("AUDITED_NOTE_PARENT_OPTIONS")

    def decrease(label):
        total = _report_row(continuation,label,5)[3]
        if total in ("-","–","—"):
            return 0
        if not total.startswith("(") or not total.endswith(")"):
            raise ValueError("AUDITED_NOTE_OPTION_RECONCILIATION")
        return _count(total[1:-1])

    lost = decrease(r"Options forfeited/lapsed/expired during the\s+year")
    exercised = decrease("Options exercised during the year")
    options_close = _count(_report_row(continuation,f"Options outstanding at {end}",5)[3])
    if exercised!=_count(allotted[0]) or opened_options+granted-lost-exercised!=options_close:
        raise ValueError("AUDITED_NOTE_OPTION_RECONCILIATION")
    result = _receipt(period,close,options_close,face,paid[0]/10,profit[0]/10,basic[0],diluted[0],eps_values[0][0],eps_values[1][0])
    return {**result,"document_pages":{"auditor":audit_page+1,"balance":balance_no+1,"capital":capital_no+1,
        "eps":eps_no+1,"parent_options":options_no+2}}


def extract(raw, company, period):
    from pypdf import PdfReader
    if not 0<len(raw)<=MAX_PDF_BYTES or not raw.startswith(b"%PDF-"):
        raise ValueError("AUDITED_REPORT_BYTES")
    pdf=PdfReader(io.BytesIO(raw),strict=True)
    if pdf.is_encrypted or not 1<=len(pdf.pages)<=MAX_PAGES:
        raise ValueError("AUDITED_REPORT_PAGES")
    auditor=[];balance=[];capital=[];eps=[];options=[]
    for i,page in enumerate(pdf.pages):
        plain=page.extract_text() or ""
        if len(plain)>180_000:
            raise ValueError("AUDITED_REPORT_TEXT_LIMIT")
        text=" ".join(plain.casefold().split())
        audit_page = "report on the audit of the consolidated financial statements" in text
        if not auditor and not audit_page:
            continue
        if "report on the audit of the standalone financial statements" in text:
            break
        balance_page = "consolidated balance sheet" in text and "equity share capital" in text
        capital_page = "equity share capital" in text and "reconciliation of equity shares outstanding" in text
        eps_page = "weighted average number of ordinary shares in computing diluted earnings per share" in text
        option_page = "share based payments" in text
        if not any((audit_page,balance_page,capital_page,eps_page,option_page)):
            continue
        layout=page.extract_text(extraction_mode="layout") or ""
        if len(layout)>180_000:
            raise ValueError("AUDITED_REPORT_TEXT_LIMIT")
        if audit_page and not layout.strip() and not auditor:
            pages = {}
            for n in range(i+1,len(pdf.pages)):
                section = pdf.pages[n].extract_text() or ""
                if len(section)>180_000:
                    raise ValueError("AUDITED_REPORT_TEXT_LIMIT")
                normalized = " ".join(section.casefold().split())
                if "report on the audit of the standalone financial statements" in normalized:
                    break
                if "report on the audit of the consolidated financial statements" in normalized:
                    raise ValueError("AUDITED_NOTE_AMBIGUOUS")
                pages[n] = section
            return _extract_million_statement(plain,pages,company,period,i)
        if audit_page:
            try:_audit(layout,company,period)
            except ValueError:continue
            auditor.append((i,layout))
        if not auditor:
            continue
        if balance_page and re.search(r"^\s*Consolidated Balance Sheet\s*$",layout,re.M|re.I):balance.append((i,layout))
        if capital_page and _note(layout,"Equity Share Capital"):capital.append((i,layout))
        if eps_page and _note(layout,"Earnings Per Share"):eps.append((i,layout))
        if option_page and (note:=_option_section(layout)):
            options.append((i,layout,note))
    audit_page, audit_text = _one(auditor, "AUDITED_REPORT_AUDITOR_REQUIRED")
    balance_page, balance_text = _one(balance, "AUDITED_REPORT_BALANCE_REQUIRED")
    capital_page, capital_text = _one(capital, "AUDITED_REPORT_CAPITAL_REQUIRED")
    eps_page, eps_text = _one(eps, "AUDITED_REPORT_EPS_REQUIRED")
    if not audit_page < balance_page < capital_page < eps_page:
        raise ValueError("AUDITED_REPORT_PAGE_ORDER")
    # The parent plan can start on a different page from EPS. Its table must be
    # on that page or in the consecutive continuations of that exact note.
    origin = _one([row for row in options if row[0] > capital_page and _parent_option_terms(row[2], company)],
                  "AUDITED_REPORT_PARENT_OPTIONS_REQUIRED")
    tables = []
    next_page = origin[0]
    for page, layout, note in options[options.index(origin):]:
        if page != next_page or note[0] != origin[2][0] or (page != origin[0] and not note[1]):
            break
        body, ends_parent_plan = _parent_option_body(note, company)
        body = body.casefold()
        if "outstanding at the end of the year" in body and "exercised during the year" in body:
            tables.append((page, layout))
        if ends_parent_plan:
            break
        next_page += 1
    options_page, options_text = _one(tables, "AUDITED_REPORT_PARENT_OPTIONS_REQUIRED")
    result = extract_notes(audit_text, balance_text, capital_text, eps_text, options_text,
                           company, period, option_origin=origin[1])
    return {**result, "document_pages": {"auditor": audit_page+1, "balance": balance_page+1,
        "capital": capital_page+1, "eps": eps_page+1, "parent_options": options_page+1}}


def parse_pdf(raw, company, period):
    try:
        result=subprocess.run([sys.executable,"-m","app.audited_capital",company,period.isoformat()],
            input=raw,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=60,check=False)
    except subprocess.TimeoutExpired:
        raise ValueError("AUDITED_REPORT_EXTRACTION_TIMEOUT") from None
    if result.returncode or not 0<len(result.stdout)<=4096:
        raise ValueError("AUDITED_REPORT_EXTRACTION_FAILED")
    try:
        decoded = json.loads(result.stdout)
    except (UnicodeError,ValueError):
        raise ValueError("AUDITED_REPORT_EXTRACTION_FAILED") from None
    if isinstance(decoded,dict):
        code = decoded.get("error")
        if decoded.keys()=={"error"} and isinstance(code,str) and code in PDF_FAILURES:
            raise ValueError(code.replace("AUDITED_NOTE_","AUDITED_REPORT_NOTE_",1))
        if ("error" not in decoded and decoded.get("status")==STATUS and decoded.get("methodology")==VERSION
                and decoded.get("period")==period.isoformat() and decoded.get("qualified") is False):
            return decoded
    raise ValueError("AUDITED_REPORT_EXTRACTION_FAILED")


def filing_comparison(note, annual):
    try:
        shares=annual["reported_share_inputs"]
        facts={"face_value_inr":shares["face_value_inr"]["year_to_date"],
               "paid_up_capital_cr":shares["paid_up_equity_capital_cr"]["year_to_date"],
               "basic_eps_inr":shares["basic_eps_continuing_inr"]["year_to_date"],
               "diluted_eps_inr":shares["diluted_eps_continuing_inr"]["year_to_date"]}
        if (note["status"]!=STATUS or note["period"]!=annual["period"] or note["qualified"] is not False
                or not all(type(v) in (int,float) and abs(v-note[key])<=.010001 for key,v in facts.items())):
            return None
        earnings=annual["year_to_date"]
        owners=earnings["owners_profit"]
        reported=note["attributable_profit_cr"]
        if type(owners) not in (int,float):return None
        if abs(owners-reported)<=.010001:return "MATCHED"
        total=earnings.get("net_profit")
        if owners==0 and type(total) in (int,float) and abs(total-reported)<=.010001:
            return OWNER_PROFIT_CONFLICT
        return None
    except (KeyError,TypeError,ValueError):return None


def agrees_with_annual(note, annual):
    return filing_comparison(note,annual)=="MATCHED"


def download(symbol, period, today):
    with httpx.Client(timeout=15,follow_redirects=False,trust_env=False) as client:
        index=fetch(client,INDEX,{"index":"equities","symbol":symbol})
        url,company=select_index(index,symbol,period,today)
        start=time.monotonic();raw=bytearray()
        with client.stream("GET",url,headers={"Accept":"application/pdf","User-Agent":"ATLAS-Research/2.0"}) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                if len(raw)+len(chunk)>MAX_PDF_BYTES or time.monotonic()-start>40:
                    raise ValueError("AUDITED_REPORT_DOWNLOAD_LIMIT")
                raw.extend(chunk)
    return {**parse_pdf(bytes(raw),company,period),"source_url":url,"source_sha256":sha256(raw).hexdigest(),
            "index_sha256":sha256(index).hexdigest()}


def table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS nse_audited_capital(
      isin TEXT PRIMARY KEY, annual_hash TEXT NOT NULL, attempted_at TEXT NOT NULL,
      next_due TEXT NOT NULL, status TEXT NOT NULL, reason TEXT, payload TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS nse_audited_capital_rotation(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),priority_streak INTEGER NOT NULL)""")


def refresh(snapshot, connect, instant, loader=download):
    from . import nse_financial_filings as f
    if snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY" or not snapshot.get("enabled") or not f.index_permitted():
        return False,False
    today=instant.astimezone(f.IST).date()
    eligible={}
    for isin,rows in collect(snapshot,instant).items():
        nse=[r for r in rows if r.get("exchange")=="NSE" and r.get("as_of")]
        if len(nse)==1 and re.fullmatch(r"[A-Z0-9._&-]{1,40}",nse[0].get("symbol","")):
            eligible[isin]=nse[0]["symbol"]
    priority={isin for _,isin in f.identify_priority({**snapshot,"sections":snapshot.get("sections",[])},instant)} & set(eligible)
    stamp=instant.isoformat();cut=(instant-timedelta(seconds=f.INTERVAL)).isoformat()
    with closing(connect()) as db,db:
        f._table(db)
        db.execute("BEGIN IMMEDIATE")
        block=db.execute("SELECT blocked_until FROM nse_financial_filing_cooldown WHERE singleton=1").fetchone()
        if block and block[0]>stamp:return False,False
        for lane in ("nse_financial_filings","nse_annual_financial_filings"):
            if db.execute(f"SELECT 1 FROM {lane} WHERE attempted_at>? OR (status='RUNNING' AND next_due>?) LIMIT 1",(cut,stamp)).fetchone():
                return False,False
        if db.execute("SELECT 1 FROM nse_audited_capital WHERE attempted_at>? LIMIT 1",
                      ((instant-timedelta(hours=2)).isoformat(),)).fetchone():return False,False
        old={row["isin"]:row for row in db.execute("SELECT * FROM nse_audited_capital")}
        due=[]
        for row in db.execute("SELECT * FROM nse_annual_financial_filings WHERE status='AVAILABLE' AND attempted_at BETWEEN ? AND ?",
                              ((instant-timedelta(days=30)).isoformat(),stamp)):
            isin=row["isin"]
            if isin not in eligible:
                continue
            try:
                annual=json.loads(row["payload"])
                period=date.fromisoformat(annual["period"])
                if not f.annual_document_valid(annual,isin,period,row["source_url"],today):
                    continue
                if not f.annual_provenance_matches(annual,annual.get("index_sha256")):
                    continue
                previous=old.get(isin)
                if previous and previous["annual_hash"]==annual["source_sha256"] and previous["next_due"]>stamp:
                    continue
                due.append((previous["attempted_at"] if previous else "",isin,period,annual))
            except (TypeError,ValueError,KeyError,AttributeError):
                continue
        if not due:return False,False
        rotation=db.execute("SELECT priority_streak FROM nse_audited_capital_rotation WHERE singleton=1").fetchone()
        streak=rotation[0] if rotation else 0
        watch=[row for row in due if row[1] in priority]
        background=[row for row in due if row[1] not in priority]
        _,isin,period,annual=min(watch if watch and (not background or streak<2) else background)
        db.execute("INSERT OR REPLACE INTO nse_audited_capital_rotation VALUES(1,?)",
                   (min(2,streak+1) if isin in priority else 0,))
        digest=annual["source_sha256"]
        db.execute("INSERT OR REPLACE INTO nse_audited_capital VALUES(?,?,?,?,'RUNNING',NULL,NULL)",
                   (isin,digest,stamp,(instant+timedelta(hours=1)).isoformat()))
    result=None;reason=None;blocked=None;status="UNAVAILABLE"
    try:
        value=loader(eligible[isin],period,today)
        comparison=filing_comparison(value,annual)
        if (comparison is None or not archive_url(value["source_url"],eligible[isin],period)
                or any(not re.fullmatch(r"[a-f0-9]{64}",value[key]) for key in ("source_sha256","index_sha256"))):
            raise ValueError("AUDITED_REPORT_RECONCILIATION")
        result={**value,"nse_symbol":eligible[isin],"annual_source_sha256":digest}
        if comparison=="MATCHED":
            status="AVAILABLE"
        else:
            status="CONFLICT_REVIEW_REQUIRED"
            reason=comparison
    except (ValueError,TypeError,KeyError,OSError,httpx.HTTPError,subprocess.SubprocessError) as error:
        reason=("TRANSPORT_TIMEOUT" if isinstance(error,httpx.TimeoutException) else
                "PUBLISHER_HTTP_REJECTED" if isinstance(error,httpx.HTTPStatusError) else
                "TRANSPORT_UNAVAILABLE" if isinstance(error,(httpx.HTTPError,OSError)) else
                str(error) if isinstance(error,ValueError) and re.fullmatch(r"AUDITED_REPORT_[A-Z_]+",str(error))
                else "AUDITED_REPORT_INVALID")
        if isinstance(error,httpx.HTTPStatusError) and error.response.status_code in (401,403,429,503):
            deadline=instant+timedelta(hours=6)
            hint=error.response.headers.get("Retry-After","")
            try:
                proposed=instant+timedelta(seconds=int(hint)) if re.fullmatch(r"[0-9]{1,12}",hint) else parsedate_to_datetime(hint)
                if proposed.tzinfo is not None:deadline=max(deadline,proposed)
            except (ValueError,TypeError,OverflowError):pass
            blocked=deadline.isoformat()
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        updated=db.execute("""UPDATE nse_audited_capital SET status=?,reason=?,payload=?,next_due=?
            WHERE isin=? AND attempted_at=? AND status='RUNNING'""",
            (status,reason,json.dumps(result,allow_nan=False) if result else None,
             (instant+timedelta(days=7 if result else 1)).isoformat(),isin,stamp)).rowcount
        if blocked:
            db.execute("""INSERT INTO nse_financial_filing_cooldown VALUES(1,?)
                ON CONFLICT(singleton) DO UPDATE SET blocked_until=max(blocked_until,excluded.blocked_until)""",(blocked,))
    return True,bool(updated and status=="AVAILABLE")


def cached(db, instant, *, include_conflicts=False):
    table(db)
    statuses=("AVAILABLE","CONFLICT_REVIEW_REQUIRED" if include_conflicts else "AVAILABLE")
    return {row["isin"]:row for row in db.execute("""SELECT * FROM nse_audited_capital
        WHERE status IN (?,?) AND attempted_at BETWEEN ? AND ?""",
        (*statuses,(instant-timedelta(days=14)).isoformat(),instant.isoformat()))}


def diagnostics(connect, instant):
    from . import nse_financial_filings as f
    if not f.index_permitted():
        return {"status":"DISABLED_OR_NOT_AUTHORIZED","fresh_receipts":0,"failure_counts":{}}
    failures={}
    with closing(connect()) as db:
        receipts=len(cached(db,instant))
        for code,count in db.execute("""SELECT reason,count(*) FROM nse_audited_capital
            WHERE status='UNAVAILABLE' AND attempted_at BETWEEN ? AND ? GROUP BY reason""",
            ((instant-timedelta(days=14)).isoformat(),instant.isoformat())):
            if isinstance(code,str) and re.fullmatch(r"(?:AUDITED_REPORT_[A-Z_]+|TRANSPORT_TIMEOUT|TRANSPORT_UNAVAILABLE|PUBLISHER_HTTP_REJECTED)",code):
                failures[code]=count
    return {"status":"AVAILABLE" if receipts else "AWAITING_EVIDENCE","fresh_receipts":receipts,"failure_counts":failures}


if __name__=="__main__":
    import resource
    resource.setrlimit(resource.RLIMIT_CPU,(40,40))
    try:
        resource.setrlimit(resource.RLIMIT_AS,(900*1024*1024,900*1024*1024))
    except (ValueError,OSError):
        # macOS rejects RLIMIT_AS; the cap stays mandatory everywhere else.
        if sys.platform!="darwin":
            raise
    try:
        value=extract(sys.stdin.buffer.read(MAX_PDF_BYTES+1),sys.argv[1],date.fromisoformat(sys.argv[2]))
    except ValueError as error:
        if str(error) not in PDF_FAILURES:
            raise
        value={"error":str(error)}
    print(json.dumps(value,allow_nan=False))
