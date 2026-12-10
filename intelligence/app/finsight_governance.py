"""Exact integrated governance HTML fields from the published NSE layout.
Only typed reported declarations are retained, never directors' identifiers,
free text, or an inferred finding of legal noncompliance.
"""
from datetime import date,timedelta
from collections import defaultdict
from .nse_pledge_filings import Tables
from .replay_evidence import exact_isin
from .finsight_disclosures import day,norm,qty

STATUS="INTEGRATED_GOVERNANCE_REPORTED_FIELDS"
NOTICE="Reported integrated governance declarations and grievance arithmetic only. No legal compliance certification, negative clearance or inferred sentiment."
APPLICABILITY={
 "compliance_report":"whether annexure i (part a) of the sebi circular dated december 31, 2024 related to compliance report on corporate governance is applicable to the entity?",
 "grievances":"whether annexure i (part b) of the sebi circular dated december 31, 2024 related to investor grievance redressal report is applicable to the entity?",
 "penalties":"whether annexure i (part d) of the sebi circular dated december 31, 2024 related to disclosure of imposition of fine or penalty is applicable to the entity?",
 "tax_disputes":"whether annexure i (part e) of the sebi circular dated december 31, 2024 related to disclosure of updates to ongoing tax litigations or disputes is applicable to the entity?",
 "loans_guarantees":"whether annexure i (part f) of the sebi circular dated december 31, 2024 related to disclosure of loans / guarantees / comfort letters / securities etc. is applicable to the entity?",
}
GRIEVANCES=("no. of investor complaints pending at the beginning of quarter","no. of investor complaints received during the quarter","no. of investor complaints disposed off during the quarter","no. of investor complaints those remaining unresolved at the end of the quarter")
CYBER="whether as per regulation 27(2)(ba) of sebi (lodr) regulations, 2015 there has been cyber security incidents or breaches or loss of data or documents during the quarter"
BOARD="the composition of board of directors is in terms of sebi (listing obligations and disclosure requirements) regulations, 2015"
def parse(raw,isin,today):
    if not exact_isin(isin) or not isinstance(raw,bytes) or not 0<len(raw)<=8_000_000:raise ValueError("GOVERNANCE_INPUT")
    parser=Tables();parser.feed(raw.decode("utf-8-sig"));parser.close()
    fields=defaultdict(set);board=set()
    wanted={"isin","type of company","date of quarter ending","type of submission",CYBER,*APPLICABILITY.values(),*GRIEVANCES}
    for t in parser.tables:
        for r in t:
            if len(r)==2 and norm(r[0]) in wanted:fields[norm(r[0])].add(r[1])
            if len(r)==3 and norm(r[1])==BOARD:board.add(norm(r[2]))
    def get(k):
        return next(iter(fields[k])) if len(fields[k])==1 else None
    if get("isin")!=isin or norm(get("type of company") or "")!="equity":raise ValueError("GOVERNANCE_IDENTITY")
    period=day(get("date of quarter ending") or "")
    if (period.month,period.day) not in ((3,31),(6,30),(9,30),(12,31)) or not today-timedelta(days=180)<=period<today:raise ValueError("GOVERNANCE_PERIOD")
    submission=norm(get("type of submission") or "")
    if submission not in ("original","new","revised"):raise ValueError("GOVERNANCE_SUBMISSION")
    def yn(k):
        v=norm(get(k) or "")
        return v=="yes" if v in ("yes","no") else None
    declarations={k:yn(v) for k,v in APPLICABILITY.items()}
    if declarations["compliance_report"] is None:raise ValueError("GOVERNANCE_SCHEMA")
    codes=[]
    cyber=yn(CYBER)
    if cyber is True:codes.append("REPORTED_CYBER_INCIDENT_REVIEW")
    board_compliance=next(iter(board)) if len(board)==1 and declarations["compliance_report"] is True and next(iter(board)) in ("yes","no") else None
    if board_compliance=="no":codes.append("REPORTED_BOARD_COMPOSITION_REVIEW")
    counts=None
    if declarations["grievances"] is True:
        try:
            start,received,disposed,end=[qty(get(k) or "") for k in GRIEVANCES]
            if start+received-disposed!=end:codes.append("REPORTED_GRIEVANCE_RECONCILIATION_REVIEW")
            else:
                counts={"opening":start,"received":received,"disposed":disposed,"unresolved":end}
                if end>0:codes.append("REPORTED_UNRESOLVED_GRIEVANCES_REVIEW")
        except ValueError:pass
    # An applicable annexure is a review lead, not proof of a penalty or debt.
    for key,code in (("penalties","PENALTY_ANNEXURE_REVIEW"),("tax_disputes","TAX_DISPUTE_ANNEXURE_REVIEW"),("loans_guarantees","RELATED_LOAN_ANNEXURE_REVIEW")):
        if declarations[key] is True:codes.append(code)
    return {"isin":isin,"period":period.isoformat(),"submission":submission,"declarations":declarations,"cyber_incident_reported":cyber,
            "board_compliance_reported":board_compliance,"grievance_counts":counts,"review_codes":sorted(codes),"qualified":False,"notice":NOTICE}
