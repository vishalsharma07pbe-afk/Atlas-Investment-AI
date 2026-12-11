"""CI-only ASGI request recorder. Buffer the complete body, replay it to FastAPI."""
import asyncio
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from app.main import app as real_app
from app import held_stock_research, portfolio_thesis, replay_evidence


def seed_held_fixture():
    # This module runs only on the isolated bridge-test stack.
    instant=datetime.now(timezone.utc)
    today=instant.astimezone(held_stock_research.IST).date()
    days=sorted(today-timedelta(days=offset) for offset in range(1,261))
    instrument={"id":900001,"exchange":"NSE","isin":"INE000A01018","symbol":"BRIDGE_FIXTURE",
                "action_context_through":days[-1].isoformat(),"corporate_action_context":"[]","latest_action_date":None}
    regular=[day for day in days if day.isoformat() not in replay_evidence.NSE_MOCK_REVIEW_DATES]
    calendar={"exchange":"NSE","through":days[-1].isoformat(),"days":[
        {"trade_date":day.isoformat(),"state":"REGULAR" if day in regular else "CLOSED"} for day in days]}
    candles=[{"trade_date":day.isoformat(),"open":100,"high":102,"low":99,"close":101,"volume":1000,
              "adjustment_status":"RAW_UNADJUSTED","revision":1,"quality_status":"VALIDATED_MANUAL",
              "source_code":"BRIDGE_FIXTURE"} for day in regular[-253:]]
    resources={"/api/v1/market-data/strategy-calendar?exchange=NSE":calendar,
               "/api/v1/market-data/instruments/900001/candles?limit=253":{"instrument":instrument,"candles":candles}}
    held_stock_research.refresh_market([instrument],portfolio_thesis.connect,resources.__getitem__,instant)


if os.getenv("ATLAS_PORTFOLIO_THESIS_ENABLED")=="true":
    seed_held_fixture()

async def app(scope, receive, send):
    if scope["type"]!="http" or scope.get("path")!="/api/v1/ai/analyze/TCS":
        await real_app(scope,receive,send)
        return
    chunks=[]
    while True:
        message=await receive()
        if message["type"]!="http.request":
            continue
        chunks.append(message.get("body",b""))
        if not message.get("more_body",False):
            break
    body=b"".join(chunks)
    Path(os.environ["ATLAS_BRIDGE_CAPTURE_FILE"]).write_bytes(body)
    print("bridge_captured_request_bytes="+str(len(body)),flush=True)
    first=True
    finished=asyncio.Event()
    async def replay():
        nonlocal first
        if first:
            first=False
            return {"type":"http.request","body":body,"more_body":False}
        await finished.wait()
        return {"type":"http.disconnect"}
    try:
        await real_app(scope,replay,send)
    finally:
        finished.set()
