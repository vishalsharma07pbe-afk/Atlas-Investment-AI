"""Conservative exact-issuer disclosure review and source-linked news status."""
from datetime import date,datetime,timedelta
from .publisher_scope import IST
from .official_announcement_leads import RISK
from .replay_evidence import exact_isin

VERSION="FINSIGHT-MATERIAL-REVIEW-1"
NOTICE="Official topic matches and exact linked document evidence require review, not proof of wrongdoing, business impairment or positive/negative sentiment. No neutral fallback."

def assess(isin,announcements,disclosures,news,instant):
    flags=set();refs=set();linked=[]
    if not exact_isin(isin):return {"methodology":VERSION,"isin":isin,"status":"UNAVAILABLE","review_codes":[],"qualified":False,"notice":NOTICE}
    for v in announcements.get("events",[])[:100]:
        try:
            stamp=datetime.fromisoformat(v["published_at"])
            if v["isin"]!=isin or not timedelta(0)<=instant-stamp<=timedelta(days=30):continue
            topics=set(v.get("topics",[]))&RISK
            if topics:flags.add("OFFICIAL_DISCLOSURE_TOPIC_REVIEW")
            if v.get("attachment"):refs.add(v["attachment"])
            refs.add(v["source_url"])
        except (ValueError,TypeError,KeyError,AttributeError):continue
    for objective,group in disclosures.get("groups",{}).items():
        for r in group.get("receipts",[])[:20]:
            if r.get("isin")!=isin or r.get("qualified") is not False:continue
            if objective=="COMPANY_ANNOUNCEMENT" and set(r.get("topics",[]))&RISK:flags.add("OFFICIAL_DISCLOSURE_TOPIC_REVIEW")
            if objective=="GOVERNANCE_FILING":
                try:recent=0<=(instant.astimezone(IST).date()-date.fromisoformat(r["period"])).days<=180
                except (ValueError,TypeError,KeyError):recent=False
                if recent and r.get("review_codes"):flags.add("OFFICIAL_GOVERNANCE_DECLARATION_REVIEW")
            if objective=="INSIDER_DISCLOSURE":
                try:recent=0<=(instant.astimezone(IST).date()-date.fromisoformat(r["filing_date"])).days<=30
                except (ValueError,TypeError,KeyError):recent=False
                if recent and r.get("revised") is True:flags.add("REVISED_INSIDER_DISCLOSURE_REVIEW")
                if recent and any(v.get("market_transaction") is True and v.get("side")=="SELL" for v in r.get("rows",[])):flags.add("REPORTED_INSIDER_MARKET_DISPOSAL_REVIEW")
            if isinstance(r.get("source_url"),str):refs.add(r["source_url"])
    if (news or {}).get("isin")==isin:
        for v in news.get("articles",[])[:100]:
            if v.get("url") in refs and isinstance(v.get("id"),str):linked.append(v["id"])
    from . import finsight_reviewed_events
    independent=finsight_reviewed_events.assess(isin,disclosures,news,instant)
    if any(v["assessment"] in ("ADVERSE","MIXED") for v in independent["assessments"]):flags.add("INDEPENDENT_MATERIAL_EVENT_REVIEW")
    return {"methodology":VERSION,"isin":isin,"status":"REVIEW_REQUIRED" if flags else "INCOMPLETE_EVIDENCE",
            "review_codes":sorted(flags),"exact_source_linked_news_ids":sorted(set(linked)),
            "sentiment_status":"INDEPENDENT_EVENT_ASSESSMENT_AVAILABLE" if independent["assessments"] else "NOT_INDEPENDENTLY_ESTABLISHED","independent_event_review":independent,"qualified":False,"notice":NOTICE}
