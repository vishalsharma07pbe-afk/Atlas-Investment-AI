import json,sqlite3
from datetime import date,datetime,timezone
from app import bse_corporate_actions as b,official_equity_history as h

DAY=date(2026,12,8)
ISIN="INE002A01018"
def raw():
    return json.dumps([{"scrip_code":500325,"short_name":"TEST","Ex_date":"08 Dec 2026","exdate":"20261208",
        "Purpose":"Stock Split From Rs.10/- to Rs.5/-"}]).encode()

def test_bse_action_exact_dated_identity(tmp_path,monkeypatch):
    monkeypatch.setattr(b,"permitted",lambda:True)
    monkeypatch.setattr(h,"permitted",lambda exchange:exchange=="BSE")
    connect=lambda:sqlite3.connect(tmp_path/"bse.db")
    instant=datetime(2026,12,9,6,tzinfo=timezone.utc)
    assert b.refresh(connect,instant,lambda *a:raw())
    assert b.current(connect,{ISIN},instant)=={}
    with connect() as db:
        h._table(db)
        db.execute("INSERT INTO official_daily_receipts VALUES(?,?,?,?,'AVAILABLE',?)",("BSE",str(DAY),instant.isoformat(),instant.isoformat(),"a"*64))
        db.execute("INSERT INTO official_bse_daily_identity VALUES(?,?,?,?,?)",(str(DAY),"500325",ISIN,"TEST","a"*64))
    assert b.current(connect,{ISIN},instant)[ISIN][0]["multiplier_exact"]=="2"
    with connect() as db:
        db.execute("UPDATE official_bse_daily_identity SET symbol='OTHER'")
    assert b.current(connect,{ISIN},instant)=={}
    monkeypatch.setattr(b,"permitted",lambda:False)
    assert b.current(lambda: (_ for _ in ()).throw(AssertionError("revoked")), {ISIN},instant)=={}

def test_bse_identity_code_requires_exact_final_file():
    header="TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol\n"
    row=f"{DAY},{DAY},CM,BSE,STK,500325,{ISIN},TEST,A,10,12,9,11,100\n"
    codes={}
    h.parse("BSE",DAY,(header+row).encode(),security_codes=codes)
    assert codes=={"500325":(ISIN,"TEST")}
    import pytest
    with pytest.raises(ValueError):b.parse(raw(),date(2026,11,1),date(2026,11,30))
