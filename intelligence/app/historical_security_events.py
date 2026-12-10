"""Reviewed individual historical security events; not a complete delisting feed.

Equity ISINs, dated exchange notices and issuer terms are retained as factual
research observations. No price history, full corporate-action ledger,
independent certification, entitlement settlement, or trade permission is
inferred. Never use the successor's historical price as the predecessor's.
"""
from dataclasses import dataclass, asdict
from datetime import date
from fractions import Fraction

from .replay_evidence import exact_isin

VERSION = "HISTORICAL-SECURITY-EVENTS-1"
NOTICE = ("Reviewed individual exchange and issuer facts only. Historical "
          "price histories, terminal return marks, cash/stock credit dates, "
          "full index membership and corpus completeness remain unverified.")

DELISTING_DIRECTORY = "https://betanseapi.nseindia.com/static/list/list-of-companies-proposed-to-be-delisted"
SYMBOL_DIRECTORY = "https://betanseapi.nseindia.com/static/market-data/securities-available-for-trading"


@dataclass(frozen=True)
class SecurityExit:
    symbol: str
    isin: str
    notice_date: str
    suspended_from: str
    last_scheduled_trade_date: str
    event_kind: str
    suspension_source: str
    identity_source: str
    successor_symbol: str | None = None
    successor_isin: str | None = None
    successor_identity_source: str | None = None
    record_date: str | None = None
    ratio_new: int | None = None
    ratio_old: int | None = None
    terms_source: str | None = None
    terms_basis: str = "UNAVAILABLE"
    later_identity_source: str | None = None
    delisting_notice_date: str | None = None
    delisting_source: str | None = None


EVENTS = (
    SecurityExit(
        "MINDTREE", "INE018I01017", "2022-11-16", "2022-11-23", "2022-11-22",
        "MERGER", "https://archives.nseindia.com/content/circulars/CML54461.pdf",
        "https://nsearchives.nseindia.com/content/press/05032007.htm",
        "LTI", "INE214T01019", "https://nsearchives.nseindia.com/content/circulars/CML37844.pdf#page=4",
        "2022-11-24", 73, 100,
        "https://www.ltm.com/news-events/press-releases/2022/lti-and-mindtree-to-start-operating-as-a-merged-entity-from-november-14-2022",
        "ISSUER_SHARE_EXCHANGE_TERMS",
        "https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_GOVERNANCE_88509_30042025135318_iXBRL_WEB.html"),
    SecurityExit(
        "INOXLEISUR", "INE312H01016", "2023-02-14", "2023-02-17", "2023-02-16",
        "MERGER", "https://archives.nseindia.com/content/circulars/CML55597.pdf",
        "https://nsearchives.nseindia.com/content/press/22022006.pdf",
        "PVR", "INE191H01014",
        "https://archives.nseindia.com/corporate/BR_PVR_2021_2022_20220800084.pdf#page=56",
        "2023-02-17", 3, 10,
        "https://nsearchives.nseindia.com/corporate/PVR_27032022150023_PVR_BM_Outcome_Final.pdf#page=8",
        "ISSUER_SHARE_EXCHANGE_TERMS",
        "https://nsearchives.nseindia.com/corporate/ixbrl/PRIOR_INTIMATION_76917_29012026181900_iXBRL_WEB.html"),
    SecurityExit(
        "HDFC", "INE001A01036", "2023-07-04", "2023-07-13", "2023-07-12",
        "MERGER", "https://archives.nseindia.com/content/circulars/CML57423.pdf",
        "https://nsearchives.nseindia.com/content/circulars/CML36876.pdf#page=4",
        "HDFCBANK", "INE040A01034",
        "https://archives.nseindia.com/content/circulars/CML57980.pdf#page=3",
        "2023-07-13", 42, 25,
        "https://www.sec.gov/Archives/edgar/data/1144967/000119312523187577/d515945d6k.htm",
        "ISSUER_SHARE_EXCHANGE_TERMS"),
    # NSE circular copies hosted by a broker; issuer allotment disclosures
    # corroborate the merger terms. Distinguish pre/post-2022 split ISINs.
    SecurityExit(
        "TATASTLBSL", "INE824B01021", "2021-11-09", "2021-11-15", "2021-11-12",
        "MERGER", "https://www.steelcitynettrade.com/Circulars/Suspension%20of%20trading%20in%20equity%20shares%20%E2%80%93%20Tata%20Steel%20BSL.pdf",
        "https://www.tatasteel.com/media/14740/tata-steel-limited.pdf",
        "TATASTEEL", "INE081A01012",
        "https://www.sec.gov/Archives/edgar/data/1100663/000175272422046354/primary_doc.xml",
        "2021-11-16", 1, 15,
        "https://archives.nseindia.com/corporate/TATASTLBSL_02112021222042_TSBSL_Reg42_IntimationofRecordDatevr.pdf",
        "ISSUER_SHARE_EXCHANGE_TERMS"),
    SecurityExit(
        "TATASTLLP", "INE674A01014", "2023-11-09", "2023-11-17", "2023-11-16",
        "MERGER", "https://www.steelcitynettrade.com/Circulars/Suspension%20of%20trading%20in%20equity%20shares%20%E2%80%93%20Tata%20Steel%20Long%20Products%20Limited.pdf",
        "https://www.sec.gov/Archives/edgar/data/1350487/000175272423125167/primary_doc.xml",
        "TATASTEEL", "INE081A01020",
        "https://www.sec.gov/Archives/edgar/data/1510337/000114554923053196/xslFormNPORT-P_X01/primary_doc.xml",
        "2023-11-17", 67, 10,
        "https://www.tatasteel.com/media/19583/tata-steel-limited-announcement-4.pdf",
        "ISSUER_SHARE_EXCHANGE_TERMS"),
    SecurityExit(
        "DHFL", "INE202B01012", "2021-06-11", "2021-06-14", "2021-06-11",
        "INSOLVENCY_DELISTING",
        "https://archives.nseindia.com/content/circulars/CML48571.pdf",
        "https://nsearchives.nseindia.com/corporate/DHFL_27072021214748_1985_Suspension_of_trading_of_NCD_dt_27072021.pdf",
        terms_source="https://nsearchives.nseindia.com/corporate/DHFL_09062021105829_1960_clarification__regarding_resolution_plan_status_dt_09062021.pdf",
        terms_basis="ISSUER_ZERO_EQUITY_VALUE_PLAN_NOT_SETTLEMENT_PROOF",
        delisting_notice_date="2021-09-29",
        delisting_source="https://archives.nseindia.com/content/circulars/CML49771.pdf"),
)
BY_ISIN = {event.isin: event for event in EVENTS}


def validate_catalog():
    if len(BY_ISIN) != len(EVENTS):
        raise ValueError("DUPLICATE_HISTORICAL_ISIN")
    for event in EVENTS:
        if not exact_isin(event.isin):
            raise ValueError("HISTORICAL_ISIN")
        notice = date.fromisoformat(event.notice_date)
        suspend = date.fromisoformat(event.suspended_from)
        last = date.fromisoformat(event.last_scheduled_trade_date)
        if not notice <= last < suspend:
            raise ValueError("HISTORICAL_EVENT_DATE")
        if event.event_kind == "MERGER":
            if (not exact_isin(event.successor_isin) or event.successor_isin == event.isin
                    or type(event.ratio_new) is not int or event.ratio_new <= 0
                    or type(event.ratio_old) is not int or event.ratio_old <= 0
                    or not event.record_date or date.fromisoformat(event.record_date) < suspend
                    or not event.terms_source or not event.successor_identity_source):
                raise ValueError("HISTORICAL_MERGER_TERMS")
        elif (event.event_kind != "INSOLVENCY_DELISTING" or event.successor_isin is not None
                or event.ratio_new is not None or event.ratio_old is not None):
            raise ValueError("HISTORICAL_EVENT_KIND")
        if event.delisting_notice_date and date.fromisoformat(event.delisting_notice_date) < suspend:
            raise ValueError("HISTORICAL_DELISTING_DATE")


validate_catalog()


def assert_tradable(isin, day):
    """Veto simulated exchange trades after a reviewed permanent exit.

    A terminal cash/stock entitlement is not an exchange trade. Missing
    catalog entries do NOT establish that trading was possible.
    """
    event = BY_ISIN.get(isin)
    if event is not None and day >= date.fromisoformat(event.suspended_from):
        raise ValueError("KNOWN_SUSPENDED_SECURITY_TRADE")


def share_entitlement(isin, old_shares):
    """Exact mathematical share entitlement; no credit or sale is asserted."""
    event = BY_ISIN.get(isin)
    if event is None or event.event_kind != "MERGER":
        raise ValueError("MERGER_TERMS_UNAVAILABLE")
    if type(old_shares) is not int or old_shares < 0:
        raise ValueError("SHARE_QUANTITY")
    total = Fraction(old_shares * event.ratio_new, event.ratio_old)
    whole = total.numerator // total.denominator
    fraction = total - whole
    return {"successor_isin": event.successor_isin, "whole_shares": whole,
            "fraction_numerator": fraction.numerator, "fraction_denominator": fraction.denominator,
            "settlement_status": "UNVERIFIED", "cash_proceeds": None}


def research_report():
    return {"methodology": VERSION, "status": "PARTIAL_REVIEWED_SECURITY_EVENTS",
            "qualified": False, "event_count": len(EVENTS), "merger_count": sum(e.event_kind == "MERGER" for e in EVENTS),
            "insolvency_delisting_count": sum(e.event_kind == "INSOLVENCY_DELISTING" for e in EVENTS), "verified_daily_price_histories": 0,
            "verified_terminal_return_marks": 0,
            "events": [{**asdict(event), "settlement_status": "UNVERIFIED"} for event in EVENTS],
            "source_leads": [{"url": DELISTING_DIRECTORY, "status": "BULK_DOWNLOAD_NOT_RETRIEVED"},
                             {"url": SYMBOL_DIRECTORY, "status": "BULK_DOWNLOAD_NOT_RETRIEVED"}],
            "notice": NOTICE}


def review_corpus(parsed):
    """Compare supplied replay dates and exact ISINs without inventing marks."""
    days, marks, members, terminal, _, _ = parsed
    observations = []
    for event in EVENTS:
        suspend = date.fromisoformat(event.suspended_from)
        before = sum(event.isin in row for day, row in zip(days, marks) if day < suspend)
        after = sum(event.isin in row and event.isin not in ended
                    for day, row, ended in zip(days, marks, terminal) if day >= suspend)
        member_after = sum(event.isin in row for day, row in zip(days, members) if day >= suspend)
        exits = [day.isoformat() for day, row in zip(days, terminal) if event.isin in row]
        observations.append({"symbol": event.symbol, "isin": event.isin,
                             "pre_suspension_observations": before,
                             "post_suspension_nonterminal_observations": after,
                             "post_suspension_membership_observations": member_after,
                             "supplied_terminal_dates": exits,
                             "terminal_mark_verified": False})
    return {"methodology": VERSION, "qualified": False, "events": observations, "notice": NOTICE}
