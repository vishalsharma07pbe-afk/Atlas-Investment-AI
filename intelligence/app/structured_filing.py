"""Bounded XBRL concept inventory for authorized document recovery.

Literal facts are leads, not normalized accounts or evidence qualification.
"""
from datetime import date
from decimal import Decimal,localcontext
from io import StringIO
import re
from xml.etree import ElementTree as ET

NS="{http://www.xbrl.org/2003/instance}"
VERSION="ATLAS-XBRL-CONTEXT-INVENTORY-1"
CONCEPTS={"RevenueFromOperations","Revenue","ProfitLoss","ProfitLossForPeriod",
          "NetCashFlowsFromUsedInOperatingActivities","CashAndCashEquivalents",
          "Equity","Assets","Liabilities","BasicEarningsPerShare","DilutedEarningsPerShare",
          "NumberOfSharesOutstanding","WeightedAverageNumberOfSharesOutstandingBasic",
          "WeightedAverageNumberOfDilutedSharesOutstanding","PurchaseOfPropertyPlantAndEquipment"}

def _date(node):
    if node is None or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}",node.text or ""):raise ValueError("XBRL_PERIOD")
    return date.fromisoformat(node.text)

def inventory(raw,isin,today):
    if not isinstance(raw,bytes) or not 0<len(raw)<=2_000_000 or not re.fullmatch(r"INE[A-Z0-9]{9}",isin):raise ValueError("XBRL_INPUT")
    text=raw.decode("utf-8-sig")
    if "\x00" in text or "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():raise ValueError("XBRL_UNSAFE")
    # Resolve lexical unit QNames within the declaring XML element's scope.
    # Never infer currency from an arbitrary unit ID or the spelling "INR".
    scopes=[];pending=[];measures={}
    try:
        parser=ET.iterparse(StringIO(text),events=("start-ns","start","end"))
        for event,value in parser:
            if event=="start-ns":
                pending.append(value)
            elif event=="start":
                scope=dict(scopes[-1]) if scopes else {}
                scope.update(pending);pending.clear()
                scopes.append(scope)
                if len(scopes)>100 or len(scope)>256:raise ValueError("XBRL_NAMESPACE_LIMIT")
            else:
                if value.tag==NS+"measure":
                    match=re.fullmatch(r"([A-Za-z_][\w.-]*):([A-Za-z_][\w.-]*)",(value.text or "").strip())
                    if match and match[1] in scopes[-1]:
                        measures[value]=(scopes[-1][match[1]],match[2])
                scopes.pop()
        root=parser.root
    except ET.ParseError:raise ValueError("XBRL_PARSE") from None
    def qname(node):
        return measures.get(node)
    def unit_kind(unit):
        money=("http://www.xbrl.org/2003/iso4217","INR")
        shares=("http://www.xbrl.org/2003/instance","shares")
        children=list(unit)
        if len(children)!=1:return None
        node=children[0]
        if node.tag==NS+"measure":
            value=qname(node)
            return "INR" if value==money else "SHARES" if value==shares else None
        if node.tag==NS+"divide":
            numerator=node.find(NS+"unitNumerator");denominator=node.find(NS+"unitDenominator")
            if len(node)==2 and numerator is not None and denominator is not None and len(numerator)==len(denominator)==1 and qname(numerator.find(NS+"measure"))==money and qname(denominator.find(NS+"measure"))==shares:return "INR_PER_SHARE"
        return None
    if root.tag!=NS+"xbrl" or sum(1 for _ in root.iter())>20_000:raise ValueError("XBRL_ROOT_OR_SIZE")
    contexts={};seen=set()
    for ctx in root.findall(NS+"context"):
        key=ctx.get("id")
        if not key or len(key)>128 or key in seen:raise ValueError("XBRL_CONTEXT")
        seen.add(key)
        identifiers=ctx.findall(NS+"entity/"+NS+"identifier")
        if len(identifiers)!=1 or (identifiers[0].text or "").strip()!=isin:continue
        period=ctx.find(NS+"period")
        if period is None:continue
        start=period.find(NS+"startDate");end=period.find(NS+"endDate");instant=period.find(NS+"instant")
        if instant is not None and start is None and end is None:
            through=_date(instant);begin=None
        elif instant is None and start is not None and end is not None:
            begin,through=_date(start),_date(end)
            if begin>through:raise ValueError("XBRL_PERIOD")
        else:continue
        if through>today:continue
        dimensional=ctx.find(".//"+NS+"segment") is not None or ctx.find(".//"+NS+"scenario") is not None
        contexts[key]={"start":begin.isoformat() if begin else None,"end":through.isoformat(),"dimensional_context":dimensional}
    if not contexts:raise ValueError("XBRL_EXACT_CONTEXT_UNAVAILABLE")
    units={}
    for unit in root.findall(NS+"unit"):
        key=unit.get("id")
        if not key or len(key)>128 or key in units:raise ValueError("XBRL_UNIT")
        units[key]=unit_kind(unit)
    facts=[];keys=set();conflicts=set()
    for fact in root:
        if not isinstance(fact.tag,str) or not fact.tag.startswith("{") or "}" not in fact.tag:continue
        namespace,name=fact.tag[1:].split("}",1)
        ctx=fact.get("contextRef");unit=fact.get("unitRef")
        if not namespace or len(namespace)>300 or name not in CONCEPTS or ctx not in contexts or unit not in units:continue
        value=(fact.text or "").strip()
        if not re.fullmatch(r"[+-]?\d{1,25}(?:\.\d{1,12})?",value):continue
        key=(namespace,name,ctx,unit)
        if key in keys:
            conflicts.add(key);continue
        keys.add(key)
        if len(facts)>=120:raise ValueError("XBRL_FACT_LIMIT")
        item={"namespace":namespace,"concept":name,"context_id":ctx,"unit_id":unit,
              "reported_lexical_value":value,"period":contexts[ctx]}
        # Unit normalization is orthogonal to concept/scope/audit semantics.
        # This is an XBRL instance, not inline XBRL: no scaling attributes.
        kind=units[unit]
        if kind and not any(k.rsplit("}",1)[-1] in ("scale","sign","format") for k in fact.attrib):
            with localcontext() as context:
                context.prec=60
                number=Decimal(value)
                if kind=="INR":
                    item.update(unit_candidate="INR_CRORE",normalized_lexical_value=format(number/Decimal(10_000_000),"f"))
                else:item.update(unit_candidate=kind,normalized_lexical_value=format(number,"f"))
        facts.append(item)
    facts=[f for f in facts if (f["namespace"],f["concept"],f["context_id"],f["unit_id"]) not in conflicts]
    if not facts:raise ValueError("XBRL_NO_UNAMBIGUOUS_CONCEPTS")
    return {"methodology":VERSION,"isin":isin,"context_count":len(contexts),"concept_candidates":facts,
            "duplicate_concept_contexts":len(conflicts),"explicit_unit_candidate_count":sum("unit_candidate" in f for f in facts),"normalized_units_verified":False,
            "scope_verified":False,"qualified":False,
            "notice":"Literal XBRL concepts only. Unit, scope, taxonomy semantics and audit status are not reconciled. Not valuation inputs."}
