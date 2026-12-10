from datetime import date
from app import qsa_xbrl_annual as x, structured_filing as s

def test_reviewed_exact_context_and_balance_only():
    digest="a"*64
    selectors={}
    candidates=[]
    for key,value in {"REVENUE":"100","NET_PROFIT":"20","TOTAL_ASSETS":"200","TOTAL_LIABILITIES":"120","TOTAL_EQUITY":"80"}.items():
        sel={"namespace":"urn:fixture","concept":key,"context_id":key,"unit_id":"inr"}
        selectors[key]=sel
        candidates.append({**sel,"period":{"start":"2025-04-01" if key in x.DURATION else None,"end":"2026-03-31","dimensional_context":False},"unit_candidate":"INR_CRORE","normalized_lexical_value":value})
    receipt={"identity":"INE002A01018","publisher":"NSE","objective":"ANNUAL_AUDITED","status":"DOCUMENT_RECEIPT_ONLY","qualified":False,"sha256":digest,"url":"https://example.test/report.xml","structured_filing_lead":{"methodology":s.VERSION,"isin":"INE002A01018","qualified":False,"concept_candidates":candidates}}
    review={"schema":x.VERSION,"isin":receipt["identity"],"publisher":"NSE","source_sha256":digest,"period":"2026-03-31","reviewed_on":"2026-04-02","expires_on":"2026-06-01","scope":"CONSOLIDATED","audit_status":"Audited","audit_opinion":"UNMODIFIED_OPINION","mappings":selectors}
    today=date(2026,4,3)
    assert x.normalize(receipt,review,today)["facts"]["TOTAL_EQUITY"]==80
    assert x.normalize(receipt,{**review,"source_sha256":"b"*64},today) is None
    candidates[-1]["normalized_lexical_value"]="81"
    assert x.normalize(receipt,review,today) is None
