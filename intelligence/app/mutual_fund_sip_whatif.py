"""Raise or lower a SIP: an illustrative side-by-side, built on plan_funds.

Shows what the change does to money put in and to a projected value under three
stated return assumptions. The assumptions are the caller's, never a forecast.
Read-only, nothing stored, no recommendation: whether the budget allows a change
is the owner's decision (Coach spec section 6, rungs 2 and 3).
"""
from decimal import Decimal,ROUND_HALF_UP
from pydantic import BaseModel,Field,model_validator
from .mutual_fund_planning import FundPlanningRequest,SipPlan,plan_funds

SCENARIOS=("careful","middle","hopeful")

class SipWhatIfRequest(BaseModel):
    monthly_contribution:Decimal=Field(gt=0,le=100000000,allow_inf_nan=False)
    years:int=Field(ge=1,le=40)
    raise_pct:Decimal=Field(default=Decimal(25),gt=0,le=100,allow_inf_nan=False)
    lower_pct:Decimal=Field(default=Decimal(25),gt=0,lt=100,allow_inf_nan=False)
    annual_step_up_pct:Decimal=Field(default=Decimal(0),ge=0,le=100,allow_inf_nan=False)
    careful_return_pct:Decimal=Field(default=Decimal(6),ge=-99,le=100,allow_inf_nan=False)
    middle_return_pct:Decimal=Field(default=Decimal(9),ge=-99,le=100,allow_inf_nan=False)
    hopeful_return_pct:Decimal=Field(default=Decimal(12),ge=-99,le=100,allow_inf_nan=False)
    @model_validator(mode="after")
    def ordered(self):
        if not self.careful_return_pct<=self.middle_return_pct<=self.hopeful_return_pct:
            raise ValueError("Return assumptions must run from careful to hopeful")
        return self

def _cents(value:Decimal)->Decimal:
    return value.quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)

def _project(monthly:Decimal,request:SipWhatIfRequest,rate:Decimal)->dict:
    result=plan_funds(FundPlanningRequest(sip=SipPlan(monthly_contribution=monthly,annual_return_pct=rate,
        years=request.years,annual_step_up_pct=request.annual_step_up_pct)))["projection"]
    return {"contributed":Decimal(result["contributed"]),"projected_value":Decimal(result["projected_value"])}

def sip_what_if(request:SipWhatIfRequest)->dict:
    current=_cents(request.monthly_contribution)
    variants={"current":current,
              "raised":_cents(current*(1+request.raise_pct/100)),
              "lowered":_cents(current*(1-request.lower_pct/100))}
    rates={"careful":request.careful_return_pct,"middle":request.middle_return_pct,"hopeful":request.hopeful_return_pct}
    table={name:{s:_project(amount,request,rates[s]) for s in SCENARIOS} for name,amount in variants.items()}
    rows=[]
    for name,amount in variants.items():
        base=table["current"]
        rows.append({"variant":name,"monthly":str(amount),"monthly_change":str(_cents(amount-current)),
            "contributed":str(table[name]["middle"]["contributed"]),
            "contributed_change":str(_cents(table[name]["middle"]["contributed"]-base["middle"]["contributed"])),
            "projected_value":{s:str(table[name][s]["projected_value"]) for s in SCENARIOS},
            "projected_value_change":{s:str(_cents(table[name][s]["projected_value"]-base[s]["projected_value"])) for s in SCENARIOS}})
    up,down=rows[1],rows[2]
    return {
        "methodology":"SIP-WHATIF-1",
        "years":request.years,
        "assumed_annual_returns_pct":{s:str(rates[s]) for s in SCENARIOS},
        "variants":rows,
        "summary":{
            "raise":"Raising by "+str(up["monthly_change"])+" a month puts in about "+str(up["contributed_change"])+
                    " more over "+str(request.years)+" years. In the middle case that adds about "+
                    str(up["projected_value_change"]["middle"])+" to the projected value.",
            "lower":"Lowering by "+str(down["monthly_change"].lstrip("-"))+" a month puts in about "+
                    str(down["contributed_change"].lstrip("-"))+" less over "+str(request.years)+
                    " years. In the middle case that reduces the projected value by about "+
                    str(down["projected_value_change"]["middle"].lstrip("-"))+"."},
        "notice":"Illustrative only. The three return rates are assumptions, not forecasts, and real returns can be lower or negative. Excludes fees, taxes and inflation. Whether a change fits your budget is your decision.",
        "source":"USER_SUPPLIED_UNVERIFIED","stored":False,"qualified":False}
