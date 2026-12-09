from datetime import date,datetime,timezone
from io import BytesIO
from zipfile import ZipFile
import sqlite3
from app import official_equity_history as h

HEADER="TradDt,BizDt,Sgmt,Src,FinInstrmTp,ISIN,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol\n"
DAY=date(2026,12,8)
ISIN="INE002A01018"

def payload(exchange):
    line=f"{DAY},{DAY},CM,{exchange},STK,{ISIN},TEST,{'EQ' if exchange=='NSE' else 'A'},10,12,9,11,100\n"
    raw=(HEADER+line).encode()
    if exchange=="BSE":return raw
    buffer=BytesIO()
    with ZipFile(buffer,"w") as z:z.writestr(h.filename(exchange,DAY),raw)
    return buffer.getvalue()

def test_final_file_identity_and_ohlc():
    for exchange in ("NSE","BSE"):
        assert h.parse(exchange,DAY,payload(exchange))[(ISIN,"TEST")]==["10","12","9","11",100]
    import pytest
    with pytest.raises(ValueError):h.parse("BSE",date(2026,12,7),payload("BSE"))
    with pytest.raises(ValueError):h.parse("BSE",DAY,payload("BSE").replace(b",12,",b",8,"))

def test_calendar_and_fallback():
    calendar={"exchange":"NSE","through":"2026-12-08","days":[{"trade_date":"2026-12-08","state":"REGULAR"},{"trade_date":"2026-12-07","state":"UNKNOWN"}]}
    assert h.session_dates(calendar,"NSE",date(2026,12,9))==("2026-12-08",)
    raw=[{"trade_date":"2026-12-08","adjustment_status":"RAW_UNADJUSTED"}]*21
    assert h.prefer(raw,[],"2026-12-08")
    assert not h.prefer(raw,[{"trade_date":"2026-12-08","adjustment_status":"ADJUSTED"}],"2026-12-08")
    assert not h.prefer(raw[:20],[],"2026-12-08")

def test_refresh_and_exact_identity(tmp_path,monkeypatch):
    monkeypatch.setattr(h,"permitted",lambda exchange:True)
    connect=lambda:sqlite3.connect(tmp_path/"history.db")
    instant=datetime(2026,12,9,tzinfo=timezone.utc)
    cal={"exchange":"BSE","through":"2026-12-08","days":[{"trade_date":"2026-12-08","state":"REGULAR"}]}
    assert h.refresh(connect,"BSE",cal,instant,lambda e,d:payload(e))
    assert not h.refresh(connect,"BSE",cal,instant,lambda e,d:payload(e))
    instrument={"exchange":"BSE","active":True,"listing_status":"ACTIVE","series":"EQ","id":5,"isin":ISIN,"symbol":"TEST"}
    result=h.load(connect,"BSE",[instrument],("2026-12-08",),instant)
    assert result[5][0]["adjustment_status"]=="RAW_UNADJUSTED"
    assert h.load(connect,"BSE",[{**instrument,"symbol":"WRONG"}],("2026-12-08",),instant)=={}
    monkeypatch.setattr(h,"permitted",lambda exchange:False)
    assert h.load(connect,"BSE",[instrument],("2026-12-08",),instant)=={}


def test_current_close_and_revised_receipt(tmp_path,monkeypatch):
    from app import company_venues
    monkeypatch.setattr(h,"permitted",lambda exchange:exchange=="BSE")
    connect=lambda:sqlite3.connect(tmp_path/"close.db")
    instant=datetime(2026,12,9,tzinfo=timezone.utc)
    cal={"exchange":"BSE","through":"2026-12-08","days":[{"trade_date":"2026-12-08","state":"REGULAR"}]}
    assert h.refresh(connect,"BSE",cal,instant,lambda e,d:payload(e))
    row={"id":5,"exchange":"BSE","isin":ISIN,"symbol":"TEST","as_of":"2026-12-08"}
    snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","sections":[{"section":"BSE","status":"READY","result":{
        "discovery_coverage":{"expected_session":"2026-12-08","calendar_status":"PUBLISHED_SESSION","calendar_checked_on":"2026-12-09"},
        "venue_observations":[row]}}]}
    h.attach_current_closes(snapshot,connect,instant)
    price=row["valuation_reference_price"]
    assert price["source"]=="BSE_UDIFF_FINAL" and price["qualified"] is False
    assert company_venues.valuation_price(snapshot,row,instant)==price
    receipts={"2026-12-08":price["source_sha256"]}
    assert h.receipts_current(connect,"BSE",receipts,instant)
    with connect() as db:
        db.execute("UPDATE official_daily_receipts SET digest=?",("b"*64,))
    assert not h.receipts_current(connect,"BSE",receipts,instant)
    monkeypatch.setattr(h,"permitted",lambda exchange:False)
    assert company_venues.valuation_price(snapshot,row,instant) is None
