"""Source-bound automatic FCFF/FCFE calculations from reviewed basis + cached filings.

No network, no inferred absence of actions, no synthetic prices or assumptions.
The operator attests supplementary accounting and capital-basis evidence.
Every observed publisher input remains bound to its original source hash.
"""
from datetime import date,datetime,timedelta
from fractions import Fraction
from pathlib import Path
from hashlib import sha256
import json,re
from . import independent_valuation as iv, nse_financial_filings as filings, nse_pledge_filings as pledge, company_venues, audited_capital, reviewed_valuation_assumptions
from .replay_evidence import exact_isin
from zoneinfo import ZoneInfo

PATH=iv.PATH.with_name("valuation-basis.json")
VERSION="RECONCILED-VALUATION-1"
BRIDGE_VERSION="RECONCILED-VALUATION-2"
SIGNED_VERSION="RECONCILED-VALUATION-3"
FINANCIAL_BASIS="FINANCIAL-COMMON-EQUITY-1"
CAPITAL_BRIDGE_VERSION="SIGNED-CAPITAL-MOVEMENTS-1"
CAPITAL_FIELDS=("outstanding_shares","fully_paid_shares","partly_paid_shares","depositary_receipt_shares",
                "convertible_shares","warrant_shares","esop_shares","fully_diluted_shares")
BALANCE_BASIS="REPORTED_BORROWINGS_PLUS_LEASES"
CAPEX=("ppe_purchases_cr","investment_property_purchases_cr","intangible_purchases_cr","intangible_development_purchases_cr","biological_asset_purchases_cr","other_long_term_asset_purchases_cr")
DEBT=("debt_security_proceeds_cr","borrowing_proceeds_cr","borrowing_repayments_cr","lease_payments_cr")
TOTALS=("investing_cash_cr","financing_cash_cr","fx_cash_effect_cr","cash_open_cr","cash_close_cr","cash_movement_cr")
def blocked(reason):return {"status":"AWAITING_EVIDENCE","reason":reason,"qualified":False}
def digest(v):return isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) is not None
def amount(v):return iv.num(v,-1e12,1e12)
def near(a,b):return abs(a-b)<=.020001 # displayed 2-lakh rounding tolerance
def obj(v):return v if isinstance(v,dict) else {}

def reviews(path=PATH, *, today=None, key_path=None):
    if not iv.permitted():return {}
    today=today or datetime.now(ZoneInfo("Asia/Kolkata")).date()
    try:
        root=json.loads(iv.bounded_read(path,iv.MAX_BYTES),object_pairs_hook=reviewed_valuation_assumptions._unique)
        review_digest=None
        if isinstance(root,dict) and ("signature" in root or "payload" in root):
            root=reviewed_valuation_assumptions.verify_envelope(root,
                key_path or reviewed_valuation_assumptions.KEY)
            if (root is None or set(root)!={"schema","authorization_attested","reviewed_on","expires_on","companies"}
                    or root["schema"]!=SIGNED_VERSION):return {}
            reviewed=date.fromisoformat(root["reviewed_on"])
            expires=date.fromisoformat(root["expires_on"])
            if not reviewed<=today<=expires<=reviewed+timedelta(days=30):return {}
            review_digest=sha256(reviewed_valuation_assumptions.canonical(root)).hexdigest()
        elif not isinstance(root,dict) or root.get("schema") not in (VERSION,BRIDGE_VERSION):
            return {}
        if root.get("authorization_attested") is not True:return {}
        rows=root["companies"]
        if not isinstance(rows,list) or len(rows)>200:return {}
        result={};duplicates=set();size=0
        for e in rows:
            if not isinstance(e,dict) or not exact_isin(e.get("isin")) or e.get("operator_reviewed") is not True:continue
            isin=e["isin"]
            if isin in result:duplicates.add(isin);continue
            if review_digest is not None:
                try:
                    policy=obj(e.get("assumption_policy"))
                    if (set(policy)!={"policy_id","sha256"} or not digest(policy.get("sha256"))
                            or not isinstance(policy.get("policy_id"),str)
                            or not re.fullmatch(r"[A-Z0-9][A-Z0-9_.-]{2,79}",policy["policy_id"])
                            or not reviewed<=date.fromisoformat(e["review_date"])<=today):continue
                except (ValueError,TypeError,KeyError):continue
            src=obj(e.get("basis_document"));name=src.get("file");h=src.get("sha256")
            if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,120}",name) or ".." in name or not digest(h):continue
            try:
                remaining=iv.MAX_TOTAL_DOCUMENT_BYTES-size
                if remaining<=0:return {}
                raw=iv.bounded_read(path.parent/name,min(iv.MAX_DOC,remaining));size+=len(raw)
                if sha256(raw).hexdigest()!=h:continue
            except (ValueError,OSError):continue
            loaded={**e,"_basis_version":root["schema"]}
            # Never trust manifest-supplied internal authentication markers.
            loaded.pop("_signed_issuer_review_sha256",None)
            loaded.pop("_financial_equity_basis",None)
            loaded.pop("_financial_dividend_basis",None)
            loaded.pop("_verified_capital_bridge",None)
            loaded.pop("_verified_price_date_documents",None)
            if review_digest is not None:
                loaded["_signed_issuer_review_sha256"]=review_digest
            if root["schema"] in (BRIDGE_VERSION,SIGNED_VERSION):
                # Consume the actual hashed movement record. A manifest entry
                # cannot substitute uncited reference cash or debt movements.
                try:
                    proof=json.loads(raw,object_pairs_hook=reviewed_valuation_assumptions._unique)
                    if proof["isin"]!=isin or proof["annual_sha256"]!=e.get("annual_sha256"):continue
                    if e.get("sector_type")=="FINANCIAL":
                        required={"schema","isin","annual_sha256","common_equity_basis"}
                        if (root["schema"]!=SIGNED_VERSION or proof["schema"]!=FINANCIAL_BASIS
                                or not required<=set(proof)
                                or set(proof)-required-{"common_dividend_basis","capital_bridge"}):continue
                        basis=proof["common_equity_basis"]
                        if not isinstance(basis,dict):continue
                        loaded["_financial_equity_basis"]=basis
                        if "common_dividend_basis" in proof:
                            if not isinstance(proof["common_dividend_basis"],dict):continue
                            loaded["_financial_dividend_basis"]=proof["common_dividend_basis"]
                    else:
                        bridge=proof["reference_balance_bridge"]
                        if proof["schema"]!=BRIDGE_VERSION or not isinstance(bridge,dict):continue
                        loaded["reference_balance_bridge"]={**bridge,"movements_sha256":h}
                        if "price_date_documents" in proof:
                            from . import price_date_reconciliation
                            if review_digest is None:continue
                            evidence=proof["price_date_documents"]
                            verified=True
                            for file,pin in price_date_reconciliation.refs(evidence).items():
                                if pin==h or file==name:verified=False;break
                                remaining=iv.MAX_TOTAL_DOCUMENT_BYTES-size
                                if remaining<=0:return {}
                                data=iv.bounded_read(path.parent/file,min(iv.MAX_DOC,remaining));size+=len(data)
                                if sha256(data).hexdigest()!=pin:verified=False;break
                            if not verified:continue
                            loaded["_verified_price_date_documents"]=evidence
                    if "capital_bridge" in proof:
                        if review_digest is None:continue
                        capital=proof["capital_bridge"]
                        if not isinstance(capital,dict):continue
                        movements=capital.get("movements")
                        if not isinstance(movements,list) or len(movements)>32:continue
                        valid=True
                        for movement in movements:
                            source=obj(obj(movement).get("source"))
                            file=source.get("file");pin=source.get("sha256")
                            if (set(source)!={"file","sha256"} or not digest(pin)
                                    or pin in (h,e.get("annual_sha256"),e.get("share_sha256"))
                                    or not isinstance(file,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,120}",file)
                                    or ".." in file):valid=False;break
                            remaining=iv.MAX_TOTAL_DOCUMENT_BYTES-size
                            if remaining<=0:return {}
                            data=iv.bounded_read(path.parent/file,min(iv.MAX_DOC,remaining));size+=len(data)
                            if sha256(data).hexdigest()!=pin:valid=False;break
                        if not valid:continue
                        loaded["_verified_capital_bridge"]=capital
                except (ValueError,TypeError,KeyError,AttributeError,OSError):continue
            result[isin]=loaded
        return {i:e for i,e in result.items() if i not in duplicates}
    except (ValueError,TypeError,OSError,KeyError,AttributeError):return {}

def capital_counts(value):
    """Validate exact components without treating weighted-average EPS as capital."""
    if not isinstance(value,dict) or any(type(value.get(k)) is not int or not 0<=value[k]<=10**15 for k in CAPITAL_FIELDS):
        return None
    cap={k:value[k] for k in CAPITAL_FIELDS}
    if (cap["outstanding_shares"]<=0 or cap["partly_paid_shares"]
            or cap["fully_paid_shares"]+cap["depositary_receipt_shares"]!=cap["outstanding_shares"]
            or cap["fully_diluted_shares"]!=cap["outstanding_shares"]+sum(cap[k] for k in
                ("convertible_shares","warrant_shares","esop_shares"))):return None
    return cap


def signed_capital_basis(review,share,price,events,cap,start,end):
    """Recompute a signed chain of exact dated capital observations.

    Positive observed crossings are mandatory to reconcile. The signed
    completeness review, not an empty event cache, establishes coverage.
    Financing effects must be reviewed separately from share-count arithmetic.
    """
    bridge=obj(review.get("_verified_capital_bridge"))
    if (review.get("_basis_version")!=SIGNED_VERSION or not digest(review.get("_signed_issuer_review_sha256"))
            or set(bridge)!={"schema","isin","share_sha256","through","complete_reviewed",
                             "no_movements_confirmed","movements"}
            or bridge["schema"]!=CAPITAL_BRIDGE_VERSION or bridge["isin"]!=review["isin"]
            or share.get("isin")!=review["isin"] or price.get("isin")!=review["isin"]
            or bridge["share_sha256"]!=share["source_sha256"] or bridge["through"]!=end.isoformat()
            or bridge["complete_reviewed"] is not True or review.get("share_actions")!=[]):return None
    movements=bridge["movements"]
    if (not isinstance(movements,list) or len(movements)>32
            or bridge["no_movements_confirmed"] is not (not movements)):return None
    from .capital_reconciliation import matches_ratio
    current=capital_counts(cap);seen=set();ratios={};previous=start
    if current is None:return None
    for movement in movements:
        if not isinstance(movement,dict):return None
        kind=movement.get("action_type")
        keys={"date","action_type","source","before","after","valuation_financing_reviewed"}
        if kind in ("SPLIT","BONUS"):keys|={"ratio_numerator","ratio_denominator"}
        elif kind not in ("RIGHTS","OTHER"):return None
        if set(movement)!=keys or movement["valuation_financing_reviewed"] is not True:return None
        day=date.fromisoformat(movement["date"])
        if not previous<day<=end:return None
        source=obj(movement["source"])
        if set(source)!={"file","sha256"} or not digest(source["sha256"]):return None
        if set(obj(movement["before"]))!=set(CAPITAL_FIELDS) or set(obj(movement["after"]))!=set(CAPITAL_FIELDS):return None
        before=capital_counts(movement["before"]);after=capital_counts(movement["after"])
        if before!=current or after is None or before==after:return None
        if kind in ("SPLIT","BONUS"):
            n=movement["ratio_numerator"];d=movement["ratio_denominator"]
            if type(n) is not int or type(d) is not int or not 1<=n<=1000 or not 1<=d<=1000:return None
            ratio=Fraction(n,d)
            if ratio==1 or kind=="BONUS" and ratio<=1:return None
            if any(before[k]*ratio!=after[k] for k in CAPITAL_FIELDS):return None
            ratios[(movement["date"],kind)]=ratio
        if kind=="RIGHTS" and after["outstanding_shares"]<=before["outstanding_shares"]:return None
        if (kind in ("RIGHTS","OTHER") or after["fully_diluted_shares"]!=after["outstanding_shares"]
                or before["fully_diluted_shares"]!=before["outstanding_shares"]):
            if review.get("dilution_financing_reviewed") is not True:return None
        seen.add((movement["date"],kind));previous=day;current=after
    for event in events:
        day=date.fromisoformat(event["date"]);kind=event["action_type"]
        if start<day<=end and kind!="DIVIDEND":
            key=(event["date"],kind)
            if key not in seen or not matches_ratio(event,ratios.get(key)):return None
    value=current["fully_diluted_shares"]
    if type(review.get("reviewed_current_diluted_shares")) is not int or review["reviewed_current_diluted_shares"]!=value:return None
    return value


def share_basis(review,share,price,events):
    cap=obj(share.get("share_capital"))
    try:
        if cap.get("status")!="REPORTED_FULL_CONVERSION_CAPITAL" or share.get("source_sha256")!=review["share_sha256"] or not digest(share["source_sha256"]):return None
        start=date.fromisoformat(share["period"]);end=date.fromisoformat(price["price_date"])
        if not 0<=(end-start).days<=150 or review.get("share_basis_through")!=end.isoformat() or review.get("share_basis_complete_reviewed") is not True:return None
        # Table I reports ordinary fully paid and DR-underlying shares in separate columns.
        # Count the underlying shares exactly once; no DR receipt ratio is inferred.
        cap=capital_counts(cap)
        if cap is None:return None
        # Potential conversion proceeds/debt treatment cannot be inferred.
        if cap["fully_diluted_shares"]!=cap["outstanding_shares"] and review.get("dilution_financing_reviewed") is not True:return None
        actions=review["share_actions"]
        if not isinstance(actions,list) or len(actions)>32 or not isinstance(events,list) or len(events)>100:return None
        if "_verified_capital_bridge" in review:
            return signed_capital_basis(review,share,price,events,cap,start,end)
        from .capital_reconciliation import matches_ratio
        factor=Fraction(1);seen=set();days=set();ratios={}
        for action in actions:
            day=date.fromisoformat(action["date"]);kind=action["action_type"];key=(action["date"],kind)
            n,d=action["post_shares"],action["pre_shares"]
            if not start<day<=end or kind not in ("SPLIT","BONUS") or key in seen or day in days or type(n) is not int or type(d) is not int or not 1<=n<=1000 or not 1<=d<=1000:return None
            ratio=Fraction(n,d)
            if ratio==1 or kind=="BONUS" and ratio<=1:return None
            factor*=ratio;seen.add(key);days.add(day);ratios[key]=ratio
        for event in events:
            day=date.fromisoformat(event["date"]);kind=event["action_type"]
            if start<day<=end and kind!="DIVIDEND":
                key=(event["date"],kind)
                if key not in seen or not matches_ratio(event,ratios.get(key)):return None
        adjusted=cap["fully_diluted_shares"]*factor
        if adjusted.denominator!=1 or not 0<adjusted<=10**15 or review.get("reviewed_current_diluted_shares")!=adjusted.numerator:return None
        return adjusted.numerator
    except (ValueError,TypeError,KeyError,AttributeError,ZeroDivisionError,OverflowError):return None

def capital_bridge_provenance(review):
    bridge=obj(review.get("_verified_capital_bridge"))
    if not bridge:return {}
    return {"capital_movement_basis":CAPITAL_BRIDGE_VERSION,
            "capital_movement_source_hashes":sorted({m["source"]["sha256"] for m in bridge["movements"]})}


def reported_cash_inputs(annual,outflow_sign=None):
    """Read exact reconciled annual cash leaves and keep financing separate."""
    cash=obj(annual.get("cash_flow_ytd"));values=obj(cash.get("reported_components_cr"))
    if cash.get("period_basis")!="FULL_FISCAL_YEAR" or cash.get("component_sign_basis")!="AS_REPORTED":return None
    if not all(amount(values.get(k)) for k in (*CAPEX,*DEBT,*TOTALS,"goodwill_purchases_cr","depreciation_amortisation_cr")) or not amount(cash.get("operating_cash_flow_cr")):return None
    cfo=cash["operating_cash_flow_cr"]
    if not near(cfo+values["investing_cash_cr"]+values["financing_cash_cr"]+values["fx_cash_effect_cr"],values["cash_movement_cr"]) or not near(values["cash_close_cr"]-values["cash_open_cr"],values["cash_movement_cr"]):return None
    if min(values["cash_open_cr"],values["cash_close_cr"],values["depreciation_amortisation_cr"])<0:return None
    # Gross capital expenditures only. Acquisitions/goodwill and investing
    # cash-flow aggregate are not substituted for explicit capital purchases.
    outflows=(*CAPEX,"borrowing_repayments_cr","lease_payments_cr")
    if outflow_sign is None:
        if all(values[key]>=0 for key in outflows):outflow_sign="POSITIVE_MAGNITUDE"
        elif all(values[key]<=0 for key in outflows):outflow_sign="NEGATIVE_CASH_FLOW"
    if outflow_sign not in ("POSITIVE_MAGNITUDE","NEGATIVE_CASH_FLOW") or values["goodwill_purchases_cr"]!=0:return None
    s=1 if outflow_sign=="POSITIVE_MAGNITUDE" else -1
    if any(s*values[k]<0 for k in outflows) or min(values[k] for k in DEBT[:2])<0:return None
    capex=sum(s*values[k] for k in CAPEX)
    net=values[DEBT[0]]+values[DEBT[1]]-s*(values[DEBT[2]]+values[DEBT[3]])
    return {"capex_cr":capex,"net_borrowing_cr":net,"operating_cash_cr":cfo,
            "depreciation_cr":values["depreciation_amortisation_cr"],"closing_cash_cr":values["cash_close_cr"],
            "cash_movement_cr":values["cash_movement_cr"],"cash_sign_basis":outflow_sign}


def cash_basis(review,annual):
    sign=review.get("outflow_sign")
    if sign not in ("POSITIVE_MAGNITUDE","NEGATIVE_CASH_FLOW"):return None
    reported=reported_cash_inputs(annual,sign)
    if reported is None:return None
    debt=dict(obj(review.get("debt_bridge")))
    if debt.get("closing_debt_basis")==BALANCE_BASIS:
        sheet=obj(annual.get("annual_balance_sheet"))
        reported_debt=sheet.get("borrowings_plus_leases_cr")
        if (sheet.get("period")!=annual.get("period") or sheet.get("units")!="INR_CRORE"
                or sheet.get("basis")!=debt["closing_debt_basis"] or not amount(reported_debt) or reported_debt<0):return None
        if "closing_debt_cr" in debt and (not amount(debt["closing_debt_cr"]) or not near(debt["closing_debt_cr"],reported_debt)):return None
        debt["closing_debt_cr"]=reported_debt
    required=("opening_debt_cr","closing_debt_cr","noncash_debt_change_cr","reference_debt_cr","reference_cash_cr","interest_outside_cfo_cr")
    if not all(amount(debt.get(k)) for k in required) or any(debt[k]<0 for k in required if k!="noncash_debt_change_cr"):return None
    if review.get("debt_cashflow_scope_reviewed") is not True or not near(debt["opening_debt_cr"]+reported["net_borrowing_cr"]+debt["noncash_debt_change_cr"],debt["closing_debt_cr"]):return None
    # Interest classified as financing is removed from operating cash for FCFE.
    return {"capex_cr":reported["capex_cr"],"net_borrowing_cr":reported["net_borrowing_cr"],
        "operating_cash_cr":reported["operating_cash_cr"]-debt["interest_outside_cfo_cr"],
        "depreciation_cr":reported["depreciation_cr"],"net_debt_cr":debt["reference_debt_cr"]-debt["reference_cash_cr"]}


def reported_balance_checkpoints(annual,interim,price,today,*,allow_archive_research=False,alternate=False):
    """Compare exact period-end balances, preserving the authority of each input.

    Recovered archive statements can support a research worksheet only. They
    cannot be promoted to native filing provenance or a reviewed price-date bridge.
    """
    from . import filing_recovery
    def archive(value):
        return (value.get("status")==filing_recovery.STATUS
                and value.get("acquisition_method")==filing_recovery.STATEMENT_VERSION
                and value.get("qualified") is False)
    try:
        from . import publisher_integration
        recovered_annual=archive(annual);recovered_interim=archive(interim)
        alternate_annual=alternate and publisher_integration.valid_annual(annual,today)
        alternate_interim=alternate and publisher_integration.valid_quarter(interim,today)
        if alternate and not (alternate_annual or alternate_interim):return None
        if (recovered_annual or recovered_interim) and not allow_archive_research:return None
        if allow_archive_research and not (recovered_annual or recovered_interim):return None
        isin=price["isin"]
        reference=date.fromisoformat(price["price_date"])
        fiscal=date.fromisoformat(annual["period"])
        quarter=date.fromisoformat(interim["period"])
        if not (exact_isin(isin) and isin==annual["isin"]==interim["isin"]
                and (alternate_annual or filings.annual_document_valid(annual,isin,fiscal,annual["source_url"],today))
                and (alternate_interim or interim["status"]=="REPORTED_CONSOLIDATED_FILING" or recovered_interim)
                and (alternate_interim or filings.valid_url(interim["source_url"]))
                and interim["scope"]=="CONSOLIDATED" and interim["units"]=="INR_CRORE"
                and interim["year_to_date_start"]==(fiscal+timedelta(days=1)).isoformat()
                and filings.fresh_period(quarter,today) and fiscal<quarter<=reference<=today):return None
        digests=[annual["source_sha256"],interim["source_sha256"]]
        unacceptable={"QUALIFIED_OPINION","ADVERSE_OPINION","DISCLAIMER_OF_OPINION","ISSUER_REPORTED_AUDIT_QUALIFICATION"}
        if len(set(digests))!=2 or annual.get("audit_opinion") in unacceptable or interim.get("audit_opinion") in unacceptable:return None
        points=[]
        for report,key,digest_,period in ((annual,"annual_balance_sheet",digests[0],fiscal),
                                          (interim,"interim_balance_sheet",digests[1],quarter)):
            block=report[key]
            debt,cash=block["borrowings_plus_leases_cr"],block["cash_equivalents_cr"]
            audit=report["year_to_date_audit_status"]
            if not (digest(digest_) and audit in ("Audited","Unaudited") and amount(debt) and amount(cash)
                    and min(debt,cash)>=0 and block["basis"]==BALANCE_BASIS and block["units"]=="INR_CRORE"
                    and block["period"]==report["period"] and period<=date.fromisoformat(report["board_approval_date"])<=reference):return None
            points.append({"period":report["period"],"source_sha256":digest_,"source_url":report["source_url"],
                           "audit_status":audit,"debt_cr":debt,"cash_cr":cash,"net_debt_cr":round(debt-cash,8)})
        close,recent=points
        status="RESEARCH_ONLY_ARCHIVE_PERIOD_CHECKPOINTS" if recovered_annual or recovered_interim else "RECONCILED_REPORTED_PERIOD_CHECKPOINTS"
        if allow_archive_research:
            close["acquisition_basis"]=filing_recovery.STATEMENT_VERSION if recovered_annual else "NATIVE_ANNUAL"
            recent["acquisition_basis"]=filing_recovery.STATEMENT_VERSION if recovered_interim else "NATIVE_QUARTER"
        if alternate:
            close["acquisition_basis"]=publisher_integration.VERSION if alternate_annual else "NATIVE_ANNUAL"
            recent["acquisition_basis"]=publisher_integration.VERSION if alternate_interim else "NATIVE_QUARTER"
        return {"status":status,"balance_basis":BALANCE_BASIS,
                "units":"INR_CRORE","fiscal_close":close,"latest_interim":recent,
                "reported_cash_change_cr":round(recent["cash_cr"]-close["cash_cr"],8),
                "reported_debt_change_cr":round(recent["debt_cr"]-close["debt_cr"],8),
                "reported_net_debt_change_cr":round(recent["net_debt_cr"]-close["net_debt_cr"],8),
                "reference_date":reference.isoformat(),"tail_days":(reference-quarter).days,"qualified":False}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return None


def reported_share_checkpoints(annual,share,today):
    """Expose dated audited and quarterly capital facts without inferring dilution clearance."""
    try:
        isin=annual["isin"];fiscal=date.fromisoformat(annual["period"])
        quarter=date.fromisoformat(share["period"])
        note=annual["audited_share_observation"];cap=share["share_capital"]
        if (not exact_isin(isin) or share.get("isin")!=isin or not fiscal<=quarter<=today
                or not filings.annual_document_valid(annual,isin,fiscal,annual["source_url"],today)
                or not audited_capital.agrees_with_annual(note,annual)
                or share.get("status")!="REPORTED_QUARTERLY_AGGREGATE"
                or not pledge.archive_url(share.get("source_url"))
                or not all(digest(v) for v in (annual.get("source_sha256"),share.get("source_sha256")))
                or annual["source_sha256"]==share["source_sha256"]
                or cap.get("status")!="REPORTED_FULL_CONVERSION_CAPITAL"):
            return None
        fields=("outstanding_shares","fully_paid_shares","partly_paid_shares","depositary_receipt_shares",
                "convertible_shares","warrant_shares","esop_shares","fully_diluted_shares")
        if (any(type(cap.get(k)) is not int or not 0<=cap[k]<=10**15 for k in fields)
                or cap["outstanding_shares"]<=0 or cap["fully_paid_shares"]!=cap["outstanding_shares"]
                or cap["partly_paid_shares"] or cap["depositary_receipt_shares"]
                or cap["fully_diluted_shares"]!=cap["outstanding_shares"]+sum(cap[k] for k in
                    ("convertible_shares","warrant_shares","esop_shares"))):return None
        conflict=(fiscal==quarter and (cap["outstanding_shares"]!=note["fiscal_close_outstanding_shares"]
                    or cap["esop_shares"]!=note["disclosed_parent_options"]))
        return {"status":"CONFLICTING_REPORTED_PERIOD_CAPITAL" if conflict else "DATED_REPORTED_CAPITAL_CHECKPOINTS",
            "isin":isin,"audited_period":fiscal.isoformat(),"quarterly_period":quarter.isoformat(),
            "audited_weighted_diluted_shares":note["diluted_weighted_average_shares"],
            "audited_fiscal_close_shares":note["fiscal_close_outstanding_shares"],
            "audited_parent_options":note["disclosed_parent_options"],
            "quarterly_outstanding_shares":cap["outstanding_shares"],
            "quarterly_full_conversion_shares":cap["fully_diluted_shares"],
            "source_hashes":[annual["source_sha256"],share["source_sha256"]],"qualified":False,
            "notice":"Different-period share counts are reported checkpoints, not a reconciled current diluted valuation basis. Conversion financing and all intervening capital actions still require review."}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return None


def source_bound_input_packet(annual,share,price,today,*,capital=None,balances=None,alternate=False,alternate_share=False):
    """Assemble reusable official issuer inputs; explicitly leave review gaps open.

    This packet is deterministic public evidence for a later independent review.
    It is never a valuation basis, current share attestation, or recommendation.
    """
    try:
        isin=annual["isin"];period=date.fromisoformat(annual["period"])
        from . import publisher_integration
        source_valid=(publisher_integration.valid_annual(annual,today) if alternate else
                      filings.annual_document_valid(annual,isin,period,annual["source_url"],today))
        if (not exact_isin(isin) or not source_valid
                or not digest(annual.get("source_sha256")) or annual.get("scope")!="CONSOLIDATED"
                or annual.get("units")!="INR_CRORE" or annual.get("year_to_date_audit_status")!="Audited"):
            return None
        sources=[{"role":"AUDITED_ANNUAL","period":annual["period"],"sha256":annual["source_sha256"],
                  "url":annual["source_url"]}]
        missing=[]
        note=obj(annual.get("audited_share_observation")) or obj(annual.get("audited_share_research"))
        audited_history=None
        note_hash=note.get("source_sha256")
        note_symbol=note.get("nse_symbol")
        comparison=audited_capital.filing_comparison(note,annual) if note else None
        if (comparison and filings.index_permitted()
                and note.get("annual_source_sha256")==annual["source_sha256"]
                and digest(note_hash) and digest(note.get("index_sha256")) and note_hash!=annual["source_sha256"]
                and isinstance(note_symbol,str) and audited_capital.archive_url(note.get("source_url"),note_symbol,period)):
            fields={"audited_weighted_diluted_shares":"diluted_weighted_average_shares",
                    "audited_fiscal_close_shares":"fiscal_close_outstanding_shares",
                    "audited_parent_options":"disclosed_parent_options"}
            if (all(type(note.get(k)) is int and 0<=note[k]<=10**13 for k in fields.values())
                    and min(note["diluted_weighted_average_shares"],note["fiscal_close_outstanding_shares"])>0):
                audited_history={"status":audited_capital.STATUS,"period":annual["period"],"source_sha256":note_hash,
                    "source_url":note["source_url"],**{k:note[v] for k,v in fields.items()},"qualified":False}
                if comparison==audited_capital.OWNER_PROFIT_CONFLICT:
                    audited_history.update(status=comparison,
                        structured_parent_profit_cr=annual["year_to_date"]["owners_profit"],
                        audited_parent_profit_cr=note["attributable_profit_cr"])
                    missing.append(comparison)
                sources.append({"role":"AUDITED_CAPITAL","period":annual["period"],"sha256":note_hash,"url":note["source_url"]})
        if capital is None:missing.append("RECONCILED_AUDITED_AND_QUARTERLY_CAPITAL_REQUIRED")
        elif capital.get("status")=="CONFLICTING_REPORTED_PERIOD_CAPITAL":
            missing.append("CONFLICTING_REPORTED_PERIOD_CAPITAL")
        # An independently reported quarterly capital checkpoint is useful
        # even when the separate audited capital note is not yet available.
        # Retain the exact source and counts without clearing any review gate.
        quarterly_capital=None
        counts=capital_counts(share.get("share_capital"))
        share_source_valid=(publisher_integration.valid_share(share,today) if alternate_share else
                            share.get("status")=="REPORTED_QUARTERLY_AGGREGATE" and pledge.archive_url(share.get("source_url")))
        if (share.get("isin")==isin and counts is not None
                and obj(share.get("share_capital")).get("status")=="REPORTED_FULL_CONVERSION_CAPITAL"
                and share_source_valid and digest(share.get("source_sha256"))
                and pledge.quarter(date.fromisoformat(share["period"]).strftime("%d-%b-%Y"),today)==date.fromisoformat(share["period"])
                and period<=date.fromisoformat(share["period"])<=today):
            if share["source_sha256"] in {source["sha256"] for source in sources}:return None
            sources.append({"role":"QUARTERLY_CAPITAL","period":share["period"],
                            "sha256":share["source_sha256"],"url":share["source_url"]})
            quarterly_capital={"status":"REPORTED_FULL_CONVERSION_CAPITAL","period":share["period"],
                "source_sha256":share["source_sha256"],"source_url":share["source_url"],**counts,"qualified":False}
            if alternate_share:
                quarterly_capital["acquisition_basis"]=publisher_integration.VERSION
                missing.append("INDEPENDENTLY_REVIEWED_ALTERNATE_SHARE_BASIS_REQUIRED")
        elif capital is not None:
            # A combined reconciliation cannot survive an invalid source.
            return None
        cash=reported_cash_inputs(annual)
        if cash is None:missing.append("COMPLETE_RECONCILED_ANNUAL_CASH_FLOW_REQUIRED")
        fcfe_cash_candidate=(round(cash["operating_cash_cr"]-cash["capex_cr"]+cash["net_borrowing_cr"],8)
                             if cash is not None else None)
        income=obj(annual.get("year_to_date"))
        income_keys=("revenue","other_income","total_income","expenses","profit_before_tax",
                     "total_tax","continuing_profit","net_profit")
        if (not all(amount(income.get(k)) for k in income_keys)
                or income["revenue"]<0 or income["total_income"]<0
                or not near(income["revenue"]+income["other_income"],income["total_income"])
                or not near(income["profit_before_tax"]-income["total_tax"],income["continuing_profit"])):
            audited_income=None
            missing.append("RECONCILED_AUDITED_INCOME_STATEMENT_REQUIRED")
        else:audited_income={k:income[k] for k in income_keys}
        candidates=obj(annual.get("reported_operating_candidates"));operating={}
        if (candidates.get("status")=="REPORTED_OPERATING_INPUT_CANDIDATES"
                and candidates.get("qualified") is False and audited_income is not None):
            finance=candidates.get("finance_cost_cr")
            ebit=candidates.get("operating_ebit_arithmetic_candidate_cr")
            if (amount(finance) and 0<=finance<=income["expenses"]+.02 and amount(ebit)
                    and near(ebit,income["profit_before_tax"]+finance-income["other_income"])
                    and near(income["total_income"]-income["expenses"],income["profit_before_tax"])):
                operating.update(finance_cost_cr=finance,operating_ebit_arithmetic_candidate_cr=ebit)
            impact=candidates.get("working_capital_cash_adjustment_cr")
            increase=candidates.get("working_capital_increase_arithmetic_candidate_cr")
            reported=obj(obj(annual.get("cash_flow_ytd")).get("reported_components_cr"))
            if (amount(impact) and amount(increase) and near(impact,-increase)
                    and reported.get("working_capital_cash_adjustment_cr")==impact):
                operating.update(working_capital_cash_adjustment_cr=impact,
                                 working_capital_increase_arithmetic_candidate_cr=increase)
        if balances is None:missing.append("DATED_ANNUAL_AND_INTERIM_BALANCES_REQUIRED")
        else:
            recent=balances.get("latest_interim")
            if (not isinstance(recent,dict) or not digest(recent.get("source_sha256"))
                    or recent["source_sha256"] in {source["sha256"] for source in sources}):return None
            sources.append({"role":"INTERIM_BALANCE","period":recent["period"],
                            "sha256":recent["source_sha256"],"url":recent["source_url"]})
        if (not price or price.get("isin")!=isin or price.get("status") not in
                ("PROVIDER_VALIDATED_RAW_CLOSE","OFFICIAL_NSE_FINAL_CLOSE")
                or price.get("qualified") is not False or not amount(price.get("price_inr"))
                or price["price_inr"]<=0 or not 0<=(today-date.fromisoformat(price["price_date"])).days<=5):
            missing.append("CURRENT_RAW_PRICE_REQUIRED")
            quote=None
        else:
            quote={"date":price["price_date"],"price_inr":price["price_inr"],"status":price["status"]}
            if price["status"]=="OFFICIAL_NSE_FINAL_CLOSE":
                if not digest(price.get("source_sha256")) or price.get("source")!="NSE_UDIFF_FINAL":return None
                quote["source_sha256"]=price["source_sha256"]
        missing.extend(("CURRENT_DILUTED_SHARE_ACTION_AND_FINANCING_REVIEW_REQUIRED",
                        "PRICE_DATE_CASH_DEBT_MOVEMENT_REVIEW_REQUIRED",
                        "AUDITED_EBIT_WORKING_CAPITAL_TAX_REVIEW_REQUIRED",
                        "INDEPENDENT_SCENARIO_ASSUMPTION_REVIEW_REQUIRED"))
        return {"status":"OFFICIAL_ISSUER_INPUT_PACKET","qualified":False,"isin":isin,
                "annual_period":period.isoformat(),"sources":sources,"reported_share_checkpoints":capital,
                "reported_audited_capital":audited_history,
                "reported_quarterly_capital":quarterly_capital,
                "reported_cash_debt_checkpoints":balances,"reported_annual_cash_inputs":cash,
                "annual_fcfe_cash_flow_arithmetic_candidate_cr":fcfe_cash_candidate,
                "reported_annual_income":audited_income,
                "reported_operating_candidates":operating or None,
                "raw_close":quote,"missing_reviews":missing,
                "notice":"Official reported inputs for review. Missing capital, balance movement, accounting and model attestations prevent an automatic valuation."}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return None


def reviewed_reference_balances(review,checkpoints):
    """Apply only independently supplied, explicitly complete dated movements."""
    if not checkpoints or checkpoints.get("status")!="RECONCILED_REPORTED_PERIOD_CHECKPOINTS":return None
    try:
        bridge=review["reference_balance_bridge"]
        interim=checkpoints["latest_interim"]
        if (bridge["interim_sha256"]!=interim["source_sha256"] or bridge["complete_reviewed"] is not True
                or bridge["through"]!=checkpoints["reference_date"] or bridge["balance_basis"]!=BALANCE_BASIS
                or bridge["movements_sha256"]!=review["basis_document"]["sha256"]
                or bridge["movements_sha256"] in (interim["source_sha256"],checkpoints["fiscal_close"]["source_sha256"])):return None
        moves=bridge["movements"]
        if not isinstance(moves,list) or len(moves)>180:return None
        if bridge["no_movements_confirmed"] is not (not moves):return None
        cash=interim["cash_cr"];debt=interim["debt_cr"];previous=date.fromisoformat(interim["period"])
        end=date.fromisoformat(bridge["through"])
        for move in moves:
            day=date.fromisoformat(move["date"])
            cash_change,debt_change=move["cash_change_cr"],move["debt_change_cr"]
            if not previous<day<=end or not amount(cash_change) or not amount(debt_change) or cash_change==debt_change==0:return None
            cash+=cash_change;debt+=debt_change;previous=day
            if not amount(cash) or not amount(debt) or min(cash,debt)<0:return None
        reviewed=obj(review.get("debt_bridge"))
        for key,value in (("reference_cash_cr",cash),("reference_debt_cr",debt)):
            if key in reviewed and (not amount(reviewed[key]) or not near(reviewed[key],value)):return None
        return {"reference_cash_cr":round(cash,8),"reference_debt_cr":round(debt,8)}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return None


def financial_equity(annual):
    """Only exact attributable parent equity; never guess the common portion."""
    block=obj(annual.get("reported_parent_equity"))
    keys=("parent_equity_cr","noncontrolling_equity_cr","total_equity_cr")
    if (block.get("basis")!="REPORTED_PARENT_EQUITY_NOT_COMMON_EQUITY"
            or block.get("qualified") is not False or block.get("period")!=annual.get("period")
            or block.get("units")!="INR_CRORE" or block.get("audit_status")!="Audited"
            or not all(amount(block.get(k)) for k in keys)
            or block["parent_equity_cr"]<=0
            or not near(block["parent_equity_cr"]+block["noncontrolling_equity_cr"],block["total_equity_cr"])):
        return None
    return {k:block[k] for k in ("basis","period","units","audit_status",*keys,"qualified")}


def reported_parent_dividends(annual):
    """Signed review still needed to identify distributions to common owners."""
    cash=obj(annual.get("cash_flow_ytd"))
    raw=obj(cash.get("reported_components_cr")).get("parent_dividends_paid_cr")
    if (cash.get("period_basis")!="FULL_FISCAL_YEAR" or cash.get("component_sign_basis")!="AS_REPORTED"
            or annual.get("year_to_date_audit_status")!="Audited" or not amount(raw)):
        return None
    return raw


def financial_dividend_model(review,annual,common,policy,today):
    """Optional separate model. Missing dividend evidence never implies zero."""
    cases=obj(policy.get("scenarios")).get("DIVIDEND_DISCOUNT")
    if cases is None:return None,"SIGNED_DIVIDEND_ASSUMPTIONS_REQUIRED"
    raw=reported_parent_dividends(annual)
    if raw is None:return None,"EXACT_REPORTED_PARENT_DIVIDENDS_REQUIRED"
    basis=obj(review.get("_financial_dividend_basis"))
    approvals=("common_dividend_scope_reviewed","payout_sustainability_reviewed",
               "regulatory_distribution_capacity_reviewed","current_share_basis_reviewed")
    if (set(basis)!={"period","outflow_sign","reported_parent_dividends_cr",
                     "noncommon_dividends_cr","annual_common_dividends_cr",*approvals}
            or basis.get("period")!=annual.get("period")
            or not all(basis.get(k) is True for k in approvals)):
        return None,"REVIEWED_COMMON_DIVIDENDS_REQUIRED"
    sign=basis["outflow_sign"]
    if sign not in ("NEGATIVE_CASH_FLOW","POSITIVE_MAGNITUDE"):
        return None,"REVIEWED_COMMON_DIVIDENDS_REQUIRED"
    gross=-raw if sign=="NEGATIVE_CASH_FLOW" else raw
    reported,noncommon,common_paid=(basis[k] for k in
        ("reported_parent_dividends_cr","noncommon_dividends_cr","annual_common_dividends_cr"))
    if (not all(amount(x) for x in (reported,noncommon,common_paid)) or gross<=0 or noncommon<0
            or common_paid<=0 or not near(gross,reported) or not near(gross-noncommon,common_paid)):
        return None,"REVIEWED_COMMON_DIVIDENDS_REQUIRED"
    model=iv.scenario({**common,"model":"DIVIDEND_DISCOUNT","annual_dividends_cr":common_paid,
                       "scenarios":cases},today)
    if not model:return None,"REVIEWED_DIVIDEND_SCENARIO_REQUIRED"
    model.update(source_basis="SIGNED_FINANCIAL_ISSUER_AND_FISCAL_COMMON_DIVIDENDS",
                 dividend_reference_period=annual["period"],annual_common_dividends_cr=common_paid)
    return model,None


def calculate_financial(review,annual,share,price,events,today,assumption_policy,*,alternate=False,alternate_share=False):
    """Signed financial-sector residual income using an explicitly dated fiscal book.

    The book is not repriced to the current quote. Never infer common equity,
    current regulatory capital or a fiscal-book/current-share reconciliation.
    """
    try:
        if (review.get("_basis_version")!=SIGNED_VERSION
                or not digest(review.get("_signed_issuer_review_sha256"))
                or review.get("operator_reviewed") is not True):return blocked("INDEPENDENT_ISSUER_REVIEW_REQUIRED")
        if not price:return blocked("CURRENT_RAW_PRICE_REQUIRED")
        isin=review["isin"];period=date.fromisoformat(annual["period"]);ref=date.fromisoformat(price["price_date"])
        reviewed=date.fromisoformat(review["review_date"])
        if not exact_isin(isin) or not all(x.get("isin")==isin for x in (annual,share,price)):
            return blocked("SCENARIO_INPUTS_INCOMPLETE")
        from . import publisher_integration
        annual_valid=(publisher_integration.valid_annual(annual,today) if alternate else
                      filings.annual_document_valid(annual,isin,period,annual["source_url"],today))
        if (not annual_valid
                or annual.get("source_sha256")!=review.get("annual_sha256")
                or (not alternate and annual.get("status")!="REPORTED_ANNUAL_FILING")
                or annual.get("audit_opinion")!="ISSUER_DECLARED_UNMODIFIED_NOT_SIGNED_REPORT_VERIFIED"
                or not period<=date.fromisoformat(annual["board_approval_date"])<=ref):
            return blocked("ANNUAL_FILING_REQUIRED")
        if (not 0<=(today-ref).days<=5 or price.get("qualified") is not False
                or not iv.num(price.get("price_inr"),.01,1e8)
                or price.get("status") not in ("PROVIDER_VALIDATED_RAW_CLOSE","OFFICIAL_NSE_FINAL_CLOSE")
                or (price.get("status")=="OFFICIAL_NSE_FINAL_CLOSE" and
                    (price.get("source")!="NSE_UDIFF_FINAL" or price.get("exchange")!="NSE" or not digest(price.get("source_sha256"))))):
            return blocked("CURRENT_RAW_PRICE_REQUIRED")
        if not ref<=reviewed<=today or (today-reviewed).days>30:return blocked("REVIEWED_ASSUMPTIONS_REQUIRED")
        share_valid=(publisher_integration.valid_share(share,today) if alternate_share else
                     share.get("status")=="REPORTED_QUARTERLY_AGGREGATE" and pledge.archive_url(share.get("source_url")))
        if not share_valid:return blocked("EXACT_SHARE_FILING_REQUIRED")
        hashes=[annual["source_sha256"],share["source_sha256"],review["basis_document"]["sha256"]]
        if not all(digest(h) for h in hashes) or len(set(hashes))!=3:return blocked("REVIEWED_SOURCE_BASIS_REQUIRED")
        note=obj(annual.get("audited_share_observation"));cap=obj(share.get("share_capital"))
        if note.get("period")==share["period"] and audited_capital.agrees_with_annual(note,annual):
            if (cap.get("outstanding_shares")!=note.get("fiscal_close_outstanding_shares")
                    or cap.get("esop_shares")!=note.get("disclosed_parent_options")):
                return blocked("CONFLICTING_DILUTED_SHARE_EVIDENCE")
        shares=share_basis(review,share,price,events)
        if shares is None:return blocked("SHARE_ACTION_RECONCILIATION_REQUIRED")
        equity=financial_equity(annual)
        basis=obj(review.get("_financial_equity_basis"))
        approvals=("common_equity_scope_reviewed","clean_surplus_scope_reviewed",
                   "regulatory_capital_basis_reviewed","financial_sector_reviewed",
                   "fiscal_book_current_share_scope_reviewed")
        if (not equity or set(basis)!={"period","reported_parent_equity_cr","noncommon_equity_cr",
                    "audited_common_equity_cr",*approvals}
                or basis.get("period")!=annual["period"]
                or not all(basis.get(k) is True for k in approvals)
                or not all(amount(basis.get(k)) for k in ("reported_parent_equity_cr","noncommon_equity_cr","audited_common_equity_cr"))
                or not near(basis["reported_parent_equity_cr"],equity["parent_equity_cr"])
                or basis["noncommon_equity_cr"]<0 or basis["audited_common_equity_cr"]<=0
                or not near(equity["parent_equity_cr"]-basis["noncommon_equity_cr"],basis["audited_common_equity_cr"])):
            return blocked("REVIEWED_COMMON_EQUITY_AND_REGULATORY_CAPITAL_REQUIRED")
        policy_ref=obj(review.get("assumption_policy"));policy=obj(assumption_policy)
        if (set(policy_ref)!={"policy_id","sha256"} or policy.get("sector_type")!="FINANCIAL"
                or policy_ref["policy_id"]!=policy.get("policy_id") or policy_ref["sha256"]!=policy.get("sha256")):
            return blocked("REVIEWED_ASSUMPTIONS_REQUIRED")
        common={"isin":isin,"operator_reviewed":True,"scope":"CONSOLIDATED_INR_CRORE",
            "sector_type":"FINANCIAL","fiscal_period_end":annual["period"],
            "review_date":review["review_date"],"price_date":price["price_date"],"price_basis":"ACTUAL_UNADJUSTED_INR",
            "same_share_basis":True,"price_inr":price["price_inr"],"diluted_shares_cr":shares/1e7}
        scenario=iv.scenario({**common,"model":"RESIDUAL_INCOME",
            "audited_common_equity_cr":basis["audited_common_equity_cr"],"clean_surplus_scope_reviewed":True,
            "regulatory_capital_basis_reviewed":True,"scenarios":obj(policy.get("scenarios")).get("RESIDUAL_INCOME")},today)
        if not scenario:return blocked("REVIEWED_ASSUMPTIONS_REQUIRED")
        scenario.update(source_hashes=hashes,source_basis="SIGNED_ALTERNATE_FINANCIAL_ISSUER_AND_FISCAL_COMMON_EQUITY" if alternate or alternate_share else "SIGNED_FINANCIAL_ISSUER_AND_FISCAL_COMMON_EQUITY",
                        book_reference_date=annual["period"])
        if price["status"]=="OFFICIAL_NSE_FINAL_CLOSE":
            scenario.update(price_source="NSE_UDIFF_FINAL",price_source_sha256=price["source_sha256"])
        models={"RESIDUAL_INCOME":scenario}
        dividend,dividend_gap=financial_dividend_model(review,annual,common,policy,today)
        if dividend:
            dividend["source_hashes"]=hashes
            if price["status"]=="OFFICIAL_NSE_FINAL_CLOSE":
                dividend.update(price_source="NSE_UDIFF_FINAL",price_source_sha256=price["source_sha256"])
            models["DIVIDEND_DISCOUNT"]=dividend
        return {"methodology":SIGNED_VERSION,"status":"RECONCILED_FINANCIAL_CONDITIONAL_SCENARIOS","qualified":False,
                "fully_diluted_shares":shares,"annual_period":annual["period"],"price_date":price["price_date"],
                "reported_parent_equity":equity,"audited_common_equity_cr":basis["audited_common_equity_cr"],
                "assumption_policy":policy_ref,"signed_issuer_review_sha256":review["_signed_issuer_review_sha256"],
                "source_hashes":hashes,"models":models,
                **capital_bridge_provenance(review),
                **({"dividend_discount_missing_evidence":dividend_gap} if dividend_gap else {}),
                "notice":"Signed research-only financial scenarios on dated fiscal evidence; not current regulatory capital, calibrated effectiveness or investment qualification."}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return blocked("SCENARIO_INPUTS_INCOMPLETE")


def calculate(review,annual,share,price,events,today,*,checkpoints=None,assumption_policy=None,alternate=False,alternate_share=False,interim=None):
    if not review:return blocked("REVIEWED_SOURCE_BASIS_REQUIRED")
    if (alternate or alternate_share) and (review.get("_basis_version")!=SIGNED_VERSION or not digest(review.get("_signed_issuer_review_sha256"))):
        return blocked("INDEPENDENT_ISSUER_REVIEW_REQUIRED")
    if review.get("sector_type")=="FINANCIAL":
        return calculate_financial(review,annual,share,price,events,today,assumption_policy,alternate=alternate,alternate_share=alternate_share)
    if not price:return blocked("CURRENT_RAW_PRICE_REQUIRED")
    try:
        isin=review["isin"];period=date.fromisoformat(annual["period"]);ref=date.fromisoformat(price["price_date"])
        if not exact_isin(isin) or review.get("operator_reviewed") is not True or review.get("sector_type")!="NON_FINANCIAL" or not digest(obj(review.get("basis_document")).get("sha256")) or not all(v.get("isin")==isin for v in (annual,share,price)):return blocked("SCENARIO_INPUTS_INCOMPLETE")
        from . import publisher_integration
        annual_valid=(publisher_integration.valid_annual(annual,today) if alternate else
                      filings.annual_document_valid(annual,isin,period,annual["source_url"],today))
        if not annual_valid or annual.get("source_sha256")!=review.get("annual_sha256"):return blocked("ANNUAL_FILING_REQUIRED")
        if annual.get("audit_opinion") in ("QUALIFIED_OPINION","ADVERSE_OPINION","DISCLAIMER_OF_OPINION","ISSUER_REPORTED_AUDIT_QUALIFICATION"):return blocked("ANNUAL_FILING_REQUIRED")
        share_valid=(publisher_integration.valid_share(share,today) if alternate_share else
                     share.get("status")=="REPORTED_QUARTERLY_AGGREGATE" and pledge.archive_url(share.get("source_url")))
        if not share_valid or not obj(share.get("share_capital")):return blocked("EXACT_SHARE_FILING_REQUIRED")
        if not 0<=(today-ref).days<=5 or price.get("status") not in ("PROVIDER_VALIDATED_RAW_CLOSE","OFFICIAL_NSE_FINAL_CLOSE") or price.get("qualified") is not False:return blocked("CURRENT_RAW_PRICE_REQUIRED")
        if price.get("status")=="OFFICIAL_NSE_FINAL_CLOSE" and (price.get("source")!="NSE_UDIFF_FINAL" or price.get("exchange")!="NSE" or not digest(price.get("source_sha256"))):return blocked("CURRENT_RAW_PRICE_REQUIRED")
        hashes=[annual["source_sha256"],share["source_sha256"],review["basis_document"]["sha256"]]
        if not all(digest(h) for h in hashes) or len(set(hashes))!=3:return blocked("REVIEWED_SOURCE_BASIS_REQUIRED")
        note=obj(annual.get("audited_share_observation"))
        if note.get("period")==share["period"] and audited_capital.agrees_with_annual(note,annual):
            cap=share["share_capital"]
            if (cap.get("outstanding_shares")!=note.get("fiscal_close_outstanding_shares")
                    or cap.get("esop_shares")!=note.get("disclosed_parent_options")):
                return blocked("CONFLICTING_DILUTED_SHARE_EVIDENCE")
        shares=share_basis(review,share,price,events)
        if shares is None:return blocked("SHARE_ACTION_RECONCILIATION_REQUIRED")
        if review.get("reference_balance_date")!=ref.isoformat() or review.get("financial_basis_reviewed") is not True:return blocked("CASH_DEBT_RECONCILIATION_REQUIRED")
        version=review.get("_basis_version",VERSION)
        if version==SIGNED_VERSION and (not digest(review.get("_signed_issuer_review_sha256"))
                or not obj(review.get("assumption_policy"))):
            return blocked("INDEPENDENT_ISSUER_REVIEW_REQUIRED")
        if version in (BRIDGE_VERSION,SIGNED_VERSION):
            # Recompute from the exact filing inputs at attach; an amended or missing
            # interim filing invalidates the supplementary movement review.
            balances=reviewed_reference_balances(review,checkpoints)
            if balances is None:return blocked("PRICE_DATE_CASH_DEBT_BRIDGE_REQUIRED")
            if checkpoints["latest_interim"]["source_sha256"] in hashes:return blocked("PRICE_DATE_CASH_DEBT_BRIDGE_REQUIRED")
            review={**review,"debt_bridge":{**obj(review.get("debt_bridge")),**balances,
                                            "closing_debt_basis":BALANCE_BASIS}}
            hashes.append(checkpoints["latest_interim"]["source_sha256"])
        document_reconciliation=None
        if "_verified_price_date_documents" in review:
            from . import price_date_reconciliation
            document_reconciliation=price_date_reconciliation.validate(review,annual,share,price,events,checkpoints,interim)
            if document_reconciliation is None:return blocked("DOCUMENT_BOUND_PRICE_DATE_RECONCILIATION_REQUIRED")
        cash=cash_basis(review,annual)
        if cash is None:return blocked("CASH_DEBT_RECONCILIATION_REQUIRED")
        date_review=date.fromisoformat(review["review_date"])
        if not ref<=date_review<=today or (today-date_review).days>30:return blocked("REVIEWED_ASSUMPTIONS_REQUIRED")
        common={"isin":isin,"operator_reviewed":True,"scope":"CONSOLIDATED_INR_CRORE","sector_type":"NON_FINANCIAL",
            "fiscal_period_end":period.isoformat(),"review_date":date_review.isoformat(),"price_date":ref.isoformat(),
            "price_basis":"ACTUAL_UNADJUSTED_INR","same_share_basis":True,"price_inr":price["price_inr"],"diluted_shares_cr":shares/1e7,**cash}
        extra=obj(review.get("fcff_inputs"))
        if not all(amount(extra.get(k)) for k in ("ebit_cr","working_capital_increase_cr","tax_rate_percent")) or not 0<=extra["tax_rate_percent"]<=50:return blocked("SCENARIO_INPUTS_INCOMPLETE")
        policy_ref=obj(review.get("assumption_policy"))
        if policy_ref:
            if (not assumption_policy or set(policy_ref)!={"policy_id","sha256"}
                    or policy_ref["policy_id"]!=assumption_policy["policy_id"]
                    or policy_ref["sha256"]!=assumption_policy["sha256"]):return blocked("REVIEWED_ASSUMPTIONS_REQUIRED")
            scenarios=assumption_policy["scenarios"]
        else:
            scenarios=obj(review.get("scenarios"))
        models={}
        for model in ("FCFF","FCFE"):
            inputs={**common,"model":model,"scenarios":scenarios.get(model)}
            if model=="FCFF":inputs.update({k:extra[k] for k in ("ebit_cr","working_capital_increase_cr","tax_rate_percent")})
            result=iv.scenario(inputs,today)
            if result is None:return blocked("REVIEWED_ASSUMPTIONS_REQUIRED")
            # Do not attach model EPS from unrelated assumption fields.
            for case in result["scenarios"]:case.pop("conditional_eps",None)
            result["source_hashes"]=hashes
            if price.get("status")=="OFFICIAL_NSE_FINAL_CLOSE":
                result["price_source"]="NSE_UDIFF_FINAL"
                result["price_source_sha256"]=price["source_sha256"]
            result["source_basis"]="SIGNED_ALTERNATE_PUBLISHER_AND_REVIEWED_SUPPLEMENT" if alternate or alternate_share else "RECONCILED_ISSUER_AND_REVIEWED_SUPPLEMENT"
            models[model]=result
        return {"methodology":version,"status":"RECONCILED_CONDITIONAL_SCENARIOS","qualified":False,
                **capital_bridge_provenance(review),
            "fully_diluted_shares":shares,"share_count_basis":"REVIEWED_FULL_CONVERSION_CAPITAL",
            "annual_period":period.isoformat(),"price_date":ref.isoformat(),"cash_reconciliation":cash,
            **({"price_date_document_reconciliation":document_reconciliation} if document_reconciliation is not None else {}),
            **({"assumption_policy":{"policy_id":assumption_policy["policy_id"],"sha256":assumption_policy["sha256"]}} if policy_ref else {}),
            **({"signed_issuer_review_sha256":review["_signed_issuer_review_sha256"]} if version==SIGNED_VERSION else {}),
            **({"price_source":"NSE_UDIFF_FINAL","price_source_sha256":price["source_sha256"]} if price.get("status")=="OFFICIAL_NSE_FINAL_CLOSE" else {}),
            "source_hashes":hashes,
            "models":models,"notice":"Automatically calculated from issuer filings and explicitly reviewed supplementary accounting, capital basis and model assumptions. Not independently audited or qualified."}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return blocked("SCENARIO_INPUTS_INCOMPLETE")

def primary_scenario(result):
    """Use the less optimistic base of both models; never cherry-pick upside."""
    if result.get("status")!="RECONCILED_CONDITIONAL_SCENARIOS" or result.get("qualified") is not False:return None
    try:
        models=result["models"]
        def base(model):
            values=[c["conditional_value_per_share"] for c in model["scenarios"] if c["case"]=="BASE"]
            if len(values)!=1 or not amount(values[0]) or model.get("qualified") is not False:raise ValueError("MODEL")
            return values[0]
        picked=min((models["FCFF"],models["FCFE"]),key=base)
        return {**picked,"selection_basis":"LOWER_OF_RECONCILED_BASE_VALUES"}
    except (ValueError,TypeError,KeyError,AttributeError):return None


def personal_cash_scenarios(packet,annual,today):
    """Historical-input sensitivity, not an approved issuer valuation.

    No synthetic reviewed flags, current dilution bridge, forward discount
    rate estimate or recommendation. Source cash candidates retain their
    original accounting limitations. Display a discounted cash stream only,
    not a price target or a market-comparable fair value.
    """
    try:
        if (packet.get("status")!="OFFICIAL_ISSUER_INPUT_PACKET" or packet.get("qualified") is not False
                or annual.get("isin")!=packet.get("isin") or annual.get("period")!=packet.get("annual_period")
                or annual.get("year_to_date_audit_status")!="Audited"
                or annual.get("audit_opinion") in ("QUALIFIED_OPINION","ADVERSE_OPINION","DISCLAIMER_OF_OPINION","ISSUER_REPORTED_AUDIT_QUALIFICATION")):
            return None
        period=date.fromisoformat(packet["annual_period"])
        if not 0<=(today-period).days<=550:return None
        sources=[s for s in packet["sources"] if s["role"]=="AUDITED_ANNUAL"]
        if len(sources)!=1 or not digest(sources[0]["sha256"]) or sources[0]["sha256"]!=annual.get("source_sha256"):return None
        cash=reported_cash_inputs(annual)
        if cash is None or cash!=packet.get("reported_annual_cash_inputs"):return None
        models={}
        fcfe=cash["operating_cash_cr"]-cash["capex_cr"]+cash["net_borrowing_cr"]
        fcff=obj(packet.get("annual_fcff_arithmetic_candidate"))
        inputs=[("FCFE",fcfe,"Reported operating cash less gross capex plus net borrowing; financing-classified interest and debt scope remain unreviewed.")]
        if amount(fcff.get("cash_flow_cr")) and fcff.get("qualified") is False:
            inputs.append(("FCFF",fcff["cash_flow_cr"],"Reported EBIT, historical effective tax and working capital arithmetic; sector suitability and forward tax remain unreviewed."))
        for model,base,notice in inputs:
            if not iv.num(base,.000001,1e12):continue
            # Fixed illustrative assumptions, NOT forecast probabilities,
            # issuer-specific estimates or an independently selected WACC.
            scenarios=[]
            for name,g,d,t in (("LOW",-5,16,2),("MIDDLE",0,13,3),("HIGH",5,10,4)):
                pv=iv.discounted_equity(base,g,d,t,0)
                if not iv.num(pv,0,1e15):break
                scenarios.append({"case":name,"growth_percent":g,"discount_percent":d,
                    "terminal_growth_percent":t,"discounted_cash_stream_cr":round(pv,4)})
            if len(scenarios)==3:
                models[model]={"cash_base_cr":round(base,4),"scenarios":scenarios,"notice":notice}
        if not models:return None
        return {"methodology":"PERSONAL-CASH-SENSITIVITY-1","status":"HISTORICAL_CASH_INPUT_SENSITIVITY",
                "fiscal_period":period.isoformat(),"source_sha256":sources[0]["sha256"],
                "models":models,"qualified":False,"independently_reviewed":False,
                "notice":"Illustrative five-year discounted cash streams plus terminal value using fixed assumptions, anchored to audited reported fiscal inputs. No debt-to-equity or diluted-share bridge, no price comparison, no target, no investment qualification."}
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):return None


def attach(stocks,evidence,snapshot,instant,path=PATH):
    if not iv.permitted():return
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    saved=reviews(path,today=today)
    assumption_policy=reviewed_valuation_assumptions.read(today)
    financial_policy=(reviewed_valuation_assumptions.read(today,reviewed_valuation_assumptions.FINANCIAL_PATH,
        sector_type="FINANCIAL") if any(r.get("sector_type")=="FINANCIAL" for r in saved.values()) else None)
    events=snapshot.get("_valuation_action_events")
    from . import capital_reconciliation
    venues=company_venues.collect(snapshot,instant)
    for row in stocks:
        isin=row["isin"]
        review=saved.get(isin)
        price=company_venues.valuation_price(snapshot,row,instant)
        candidates=[r for _,r in evidence if r.get("isin")==isin and r.get("as_of")==row["as_of"]]
        conflicting=[]
        def unique(key):
            values=[r[key] for r in candidates if isinstance(r.get(key),dict) and r[key]]
            if not values:return {}
            # Retrieval timestamp differences alone are not conflicting facts.
            # Exact typed facts and all provenance other than retrieval time
            # must agree before any cached independent valuation can survive.
            # Venue-specific comparison and display notices are not publisher
            # facts. Do not let differing provider comparisons create a false
            # issuer filing conflict for identical consolidated receipts.
            def content(v):return {k:x for k,x in v.items() if k not in ("retrieved_at","comparison","notice")}
            if any(content(v)!=content(values[0]) for v in values):
                conflicting.append(key);return {}
            def stamp(v):
                try:
                    t=datetime.fromisoformat(v.get("retrieved_at",""))
                    return t.timestamp() if t.tzinfo is not None else float("-inf")
                except (TypeError,ValueError,OverflowError):return float("-inf")
            return max(values,key=stamp)
        annual=unique("independent_annual_financial_evidence");share=unique("independent_pledge_evidence")
        interim=unique("independent_financial_evidence")
        if conflicting:
            row.pop("valuation_scenario",None)
            row["automated_valuation"]={**blocked("CONFLICTING_EXACT_ISSUER_EVIDENCE"),
                "conflicting_evidence":conflicting,"missing_dependencies":["CONFLICTING_EXACT_ISSUER_EVIDENCE"]}
            continue
        # Report all missing dependencies together instead of requiring a
        # new diagnostic/deployment each time the first missing gate clears.
        gaps=[]
        method = annual.get("acquisition_method")
        source_allowed = filings.permitted() and (
            method == filings.ANNUAL_ARCHIVE_METHOD or method == filings.ANNUAL_INDEX_METHOD
            and filings.index_permitted() and annual.get("index_source") == filings.INDEX
            and digest(annual.get("index_sha256")))
        def current_source(value, days):
            try:
                stamp=datetime.fromisoformat(value["retrieved_at"])
                return stamp.tzinfo is not None and instant-timedelta(days=days)<=stamp<=instant
            except (ValueError,TypeError,KeyError):return False
        annual_allowed=(source_allowed and annual.get("status")=="REPORTED_ANNUAL_FILING"
                        and current_source(annual,30))
        from . import publisher_integration
        alt_data=snapshot.get("_trusted_publisher_evidence") or {}
        alternate=False;alternate_interim=False
        alt_annual=alt_quarter=alt_share=None
        signed=bool(review and review.get("_basis_version")==SIGNED_VERSION and digest(review.get("_signed_issuer_review_sha256")))
        if alt_data.get("receipts"):
            alt_annual,ac=publisher_integration.latest_statement(publisher_integration.select(alt_data,isin,"ANNUAL_AUDITED",instant),today)
            alt_quarter,qc=publisher_integration.latest_statement(publisher_integration.select(alt_data,isin,"QUARTERLY_FILING",instant),today)
            if ac or qc or publisher_integration.conflicts(annual,alt_annual) or publisher_integration.conflicts(interim,alt_quarter):
                row.pop("valuation_scenario",None)
                row["automated_valuation"]={**blocked("CONFLICTING_ARCHIVE_FILING_EVIDENCE"),"missing_dependencies":["CONFLICTING_TRUSTED_PUBLISHER_EVIDENCE"]}
                continue
            if (signed and not annual_allowed and alt_annual and publisher_integration.valid_annual(alt_annual,today)
                    and alt_annual["source_sha256"]==review.get("annual_sha256") and current_source(alt_annual,1)
                    and price and date.fromisoformat(alt_annual["board_approval_date"])<=date.fromisoformat(price["price_date"])):
                annual=alt_annual;annual_allowed=True;alternate=True;method=publisher_integration.VERSION
            if signed and (not interim or not current_source(interim,7)) and alt_quarter and publisher_integration.valid_quarter(alt_quarter,today):
                bridge=obj(review.get("reference_balance_bridge"))
                if alt_quarter["source_sha256"]==bridge.get("interim_sha256") and current_source(alt_quarter,1):
                    interim=alt_quarter;alternate_interim=True
        share_allowed=(pledge.permitted() and bool(obj(share.get("share_capital")))
                       and current_source(share,7))
        alternate_share=False
        if alt_data.get("receipts"):
            alt_share,sc=publisher_integration.latest_share(publisher_integration.select(alt_data,isin,"SHARE_CAPITAL",instant),today)
            if sc or (share_allowed and alt_share and share.get("period")==alt_share["period"] and capital_counts(share["share_capital"])!=capital_counts(alt_share["share_capital"])):
                row.pop("valuation_scenario",None)
                row["automated_valuation"]={**blocked("CONFLICTING_DILUTED_SHARE_EVIDENCE"),"missing_dependencies":["CONFLICTING_TRUSTED_PUBLISHER_EVIDENCE"]}
                continue
            if (alt_share and review and review.get("_basis_version")==SIGNED_VERSION and digest(review.get("_signed_issuer_review_sha256"))
                and alt_share["source_sha256"]==review.get("share_sha256") and current_source(alt_share,1)
                and (not share_allowed or alt_share["period"]>=share["period"])):
                share=alt_share;share_allowed=True;alternate_share=True
        if not annual_allowed:
            gaps.append("ANNUAL_FILING_REQUIRED")
        if not share_allowed:gaps.append("EXACT_SHARE_FILING_REQUIRED")
        if not price:gaps.append("CURRENT_RAW_PRICE_REQUIRED")
        if not review:gaps.append("REVIEWED_SOURCE_BASIS_REQUIRED")
        checkpoints=None
        if annual_allowed and interim and price:
            try:
                intermediate_stamp=datetime.fromisoformat(interim["retrieved_at"])
                annual_stamp=datetime.fromisoformat(annual["retrieved_at"])
                if (instant-timedelta(days=7)<=intermediate_stamp<=instant and
                        instant-timedelta(days=30)<=annual_stamp<=instant):
                    checkpoints=reported_balance_checkpoints(annual,interim,price,today,alternate=alternate or alternate_interim)
            except (ValueError,TypeError,KeyError):
                pass
        balance={"reported_cash_debt_checkpoints":checkpoints} if checkpoints else {}
        issuer_events=None
        if isinstance(events,dict) and price:
            issuer_events=capital_reconciliation.merge_events(events.get(isin,[]),venues.get(isin,[]),
                date.fromisoformat(price["price_date"]))
        if share_allowed and issuer_events is not None:
            capital_worksheet=capital_reconciliation.worksheet(share,issuer_events,price)
            if capital_worksheet:balance["capital_reconciliation"]=capital_worksheet
        if checkpoints:
            from . import issuer_cash_reconciliation
            worksheet=issuer_cash_reconciliation.reconcile(annual,interim,checkpoints)
            if worksheet:balance["issuer_cash_reconciliation"]=worksheet
        if annual_allowed and share_allowed and not alternate_share:
            capital=reported_share_checkpoints(annual,share,today)
            if capital:
                balance["reported_share_checkpoints"]=capital
                if issuer_events is not None:
                    fiscal_bridge=capital_reconciliation.fiscal_bridge(capital,issuer_events)
                    if fiscal_bridge:balance["fiscal_capital_reconciliation"]=fiscal_bridge
        packet=source_bound_input_packet(annual,share if share_allowed else {},price,today,capital=balance.get("reported_share_checkpoints"),
            balances=checkpoints,alternate=alternate,alternate_share=alternate_share) if annual_allowed else None
        if packet:
            packet["acquisition_basis"]=method
            packet["annual_retrieved_at"]=annual["retrieved_at"]
        # Recovery remains a distinct research source, not native provenance.
        from . import filing_recovery, analyst_source_discovery
        recovered=unique("recovered_annual_financial_evidence")
        recovered_quarter=unique("recovered_quarterly_financial_evidence")
        conflict=bool(conflicting) or any(r.get("recovered_filing_conflict") is True for r in candidates)
        if conflict:
            row.pop("valuation_scenario",None)
            row["automated_valuation"]={**blocked("CONFLICTING_ARCHIVE_FILING_EVIDENCE"),
                                       "missing_dependencies":["CONFLICTING_ARCHIVE_FILING_EVIDENCE",*gaps]}
            continue
        def valid_recovery(value):
            return (value.get("acquisition_method")==filing_recovery.STATEMENT_VERSION
                    and value.get("status")==filing_recovery.STATUS
                    and value.get("qualified") is False and value.get("isin")==isin
                    and current_source(value,1))
        if filings.permitted() and analyst_source_discovery.enabled():
            research_annual=annual if annual_allowed else recovered if valid_recovery(recovered) else {}
            research_interim=interim if (interim.get("status")=="REPORTED_CONSOLIDATED_FILING"
                and current_source(interim,7)) else recovered_quarter if valid_recovery(recovered_quarter) else {}
            archive_points=None
            if research_annual and research_interim and price and checkpoints is None:
                archive_points=reported_balance_checkpoints(research_annual,research_interim,price,today,
                    allow_archive_research=True)
                if archive_points:
                    balance["reported_archive_cash_debt_checkpoints"]=archive_points
            if research_annual and not annual_allowed:
                packet=source_bound_input_packet(research_annual,share if share_allowed else {},price,today,
                                                balances=archive_points)
                if packet:
                    packet["acquisition_basis"]=filing_recovery.STATEMENT_VERSION
                    packet["annual_retrieved_at"]=research_annual["retrieved_at"]
                    packet["missing_reviews"].append("NATIVE_OR_INDEPENDENTLY_REVIEWED_ARCHIVE_BASIS_REQUIRED")
            elif archive_points and packet:
                # The native annual is valid but the interim archive remains
                # review-only. Rebuild the packet without changing the native
                # checkpoints supplied to the actual calculation below.
                archive_packet=source_bound_input_packet(annual,share if share_allowed else {},price,today,
                    capital=balance.get("reported_share_checkpoints"),balances=archive_points)
                if archive_packet:
                    archive_packet["acquisition_basis"]=method
                    archive_packet["annual_retrieved_at"]=annual["retrieved_at"]
                    archive_packet["missing_reviews"].append("NATIVE_OR_INDEPENDENTLY_REVIEWED_ARCHIVE_BASIS_REQUIRED")
                    packet=archive_packet
        # Prepare unsigned review inputs from the same authorized alternate
        # receipts even before a reviewer has signed. Keep these observations
        # separate from annual_allowed, share_allowed and calculation checkpoints.
        research_a=annual if annual_allowed else alt_annual
        research_i=interim if interim and current_source(interim,7) and interim.get("status")=="REPORTED_CONSOLIDATED_FILING" else alt_quarter
        research_s=share if share_allowed else alt_share
        alt_a=bool(research_a and publisher_integration.valid_annual(research_a,today) and current_source(research_a,1))
        alt_i=bool(research_i and publisher_integration.valid_quarter(research_i,today) and current_source(research_i,1))
        alt_s=bool(research_s and publisher_integration.valid_share(research_s,today) and current_source(research_s,1))
        if research_a and (alt_a or alt_i or alt_s) and (annual_allowed or alt_a):
            research_points=reported_balance_checkpoints(research_a,research_i,price,today,alternate=alt_a or alt_i) if research_i and price else None
            research_packet=source_bound_input_packet(research_a,research_s or {},price,today,
                capital=balance.get("reported_share_checkpoints") if annual_allowed and share_allowed and not alternate_share else None,
                balances=research_points,alternate=alt_a,alternate_share=alt_s)
            if research_packet:
                # Never replace a packet containing a different annual basis or
                # a more complete native worksheet merely to prefer a publisher.
                old_roles={s["role"]:s["sha256"] for s in obj(packet).get("sources",[])}
                new_roles={s["role"]:s["sha256"] for s in research_packet["sources"]}
                if not packet or (old_roles.items()<=new_roles.items() and len(new_roles)>len(old_roles)):
                    research_packet["acquisition_basis"]=publisher_integration.VERSION if alt_a else method
                    research_packet["annual_retrieved_at"]=research_a["retrieved_at"]
                    research_packet["missing_reviews"].append("INDEPENDENTLY_REVIEWED_ALTERNATE_PUBLISHER_BASIS_REQUIRED")
                    packet=research_packet
        if packet:
            if "capital_reconciliation" in balance:
                packet["capital_reconciliation"]=balance["capital_reconciliation"]
            if "fiscal_capital_reconciliation" in balance:
                packet["fiscal_capital_reconciliation"]=balance["fiscal_capital_reconciliation"]
            if "issuer_cash_reconciliation" in balance:
                packet["issuer_cash_reconciliation"]=balance["issuer_cash_reconciliation"]
            # A deterministic arithmetic candidate is not a reviewed discount
            # rate, statutory tax rate, or completed FCFF valuation. Use only
            # the exact annual income, working-capital and cash inputs.
            cash=obj(packet.get("reported_annual_cash_inputs"))
            operating=obj(packet.get("reported_operating_candidates"))
            income=obj(packet.get("reported_annual_income"))
            pbt=income.get("profit_before_tax");tax=income.get("total_tax")
            if (amount(pbt) and pbt>0 and amount(tax) and 0<=tax<=pbt
                    and all(amount(operating.get(k)) for k in ("operating_ebit_arithmetic_candidate_cr","working_capital_increase_arithmetic_candidate_cr"))
                    and all(amount(cash.get(k)) for k in ("capex_cr","depreciation_cr"))):
                rate=tax/pbt
                candidate=operating["operating_ebit_arithmetic_candidate_cr"]*(1-rate)+cash["depreciation_cr"]-cash["capex_cr"]-operating["working_capital_increase_arithmetic_candidate_cr"]
                if amount(candidate):
                    packet["annual_fcff_arithmetic_candidate"]={"cash_flow_cr":round(candidate,8),
                        "historical_effective_tax_percent":round(rate*100,8),"qualified":False,
                        "notice":"Historical effective tax and reported operating leaves; sector, accounting adjustments and forward tax assumptions require independent review."}
            if annual_allowed:
                equity=financial_equity(annual)
                if equity:
                    packet["reported_parent_equity"]=equity
                    packet["financial_sector_missing_reviews"]=["REVIEWED_COMMON_EQUITY_AND_REGULATORY_CAPITAL_REQUIRED",
                        "INDEPENDENT_SCENARIO_ASSUMPTION_REVIEW_REQUIRED"]
                    raw_dividends=reported_parent_dividends(annual)
                    if raw_dividends is not None:
                        packet["reported_parent_dividends_cash_flow_cr"]=raw_dividends
                        packet["financial_sector_missing_reviews"].append("REVIEWED_COMMON_DIVIDENDS_REQUIRED")
            balance["source_bound_input_packet"]=packet
        # Contradictory capital observations must not leave an older external
        # valuation on display, even when the ordinary signed review is absent.
        dated=obj(balance.get("capital_reconciliation"))
        tail_conflict=issuer_events is not None and share_allowed and any(
            e.get("multiplier_conflict") is True and share["period"]<e["date"]<=price["price_date"]
            for e in issuer_events)
        if dated.get("same_period_conflicts") or tail_conflict:
            row.pop("valuation_scenario",None)
            row["automated_valuation"]={**blocked("CONFLICTING_REPORTED_CAPITAL_ACTIONS"),
                "missing_dependencies":["CONFLICTING_REPORTED_CAPITAL_ACTIONS",*gaps],**balance}
            continue
        # Separate research output from the signed valuation decision lane.
        # Match the selected packet to the same current authorized annual
        # receipt, rather than mixing inputs from another source or period.
        if packet:
            source_hash=packet["sources"][0]["sha256"]
            for candidate in (annual,recovered,alt_annual):
                if candidate and candidate.get("source_sha256")==source_hash and current_source(candidate,30):
                    sensitivity=personal_cash_scenarios(packet,candidate,today)
                    if sensitivity:
                        row["personal_cash_scenarios"]=sensitivity
                        break
        if gaps:
            row["automated_valuation"]={**blocked(gaps[0]),"missing_dependencies":gaps,**balance}
            continue
        try:
            for source,age in ((annual,30),(share,7)):
                stamp=datetime.fromisoformat(source["retrieved_at"])
                if stamp.tzinfo is None or not instant-timedelta(days=age)<=stamp<=instant:raise ValueError("STALE")
        except (ValueError,TypeError,KeyError):
            row["automated_valuation"]=blocked("SCENARIO_INPUTS_INCOMPLETE");continue
        if not isinstance(events,dict):
            row["automated_valuation"]=blocked("SHARE_ACTION_RECONCILIATION_REQUIRED");continue
        result=calculate(review,annual,share,price,issuer_events if issuer_events is not None else events.get(isin,[]),today,
            checkpoints=checkpoints,assumption_policy=financial_policy if review.get("sector_type")=="FINANCIAL" else assumption_policy,alternate=alternate,alternate_share=alternate_share,interim=interim)
        row["automated_valuation"]={**result,**balance}
        primary=primary_scenario(result)
        if primary is not None:
            # Do not overwrite an independently supplied reviewed valuation.
            # Keep the more conservative base when both are available.
            previous=row.get("valuation_scenario")
            if previous is not None:
                old=[c.get("conditional_value_per_share") for c in previous.get("scenarios",[]) if c.get("case")=="BASE"]
                new=[c["conditional_value_per_share"] for c in primary["scenarios"] if c["case"]=="BASE"]
                if len(old)!=1 or not amount(old[0]) or abs(previous.get("price_inr",0)-primary["price_inr"])>.0051:
                    row.pop("valuation_scenario",None)
                    row["valuation_reference_status"]="CONFLICTING_REVIEWED_PRICE"
                    continue
                if old[0]<=new[0]:continue
            row["valuation_scenario"]=primary
