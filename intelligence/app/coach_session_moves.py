"""Coach moves that need numbers typed in for one session: rungs 2, 3, 4 and 6 and the rung 5 mix path
(docs/ATLAS_COACH_MOVE_RULES.md, decisions of 11 Dec 2026).

Nothing here is stored, logged or sent anywhere. A request is read, answered and forgotten. A rung with any missing
input is disabled with the words "add your numbers to see this"; no value is ever assumed. Only funds the owner already
holds are ever named. Research only: it never says sell or buy. All thresholds are "owner-approved default"."""
from datetime import date,timedelta
from decimal import Decimal,ROUND_CEILING,ROUND_FLOOR,ROUND_HALF_UP
from typing import Literal
import calendar,re
from pydantic import BaseModel,ConfigDict,Field

VERSION="SESSION-MOVES-1"
# --- thresholds (owner-approved default, 11 Dec 2026) ---
GOAL_GAP_PERCENT=Decimal(10)        # T5: a goal shortfall of at least this share of the target matters
BUDGET_STRAIN_PERCENT=Decimal(80)   # T6: total SIP above this share of the monthly investable amount strains the budget
CUSHION_MONTHS=Decimal(6)           # T7: emergency savings, in months of expenses
GOAL_CLOSE_MONTHS=36                # T8: a goal this close or closer is "close"
MAX_CHANGE_PERCENT=25               # T9: a SIP is raised or lowered by at most this share per review
MAX_PAUSE_MONTHS=6                  # T10
NEED_WINDOW_MONTHS=12               # T11: a cash need this close or closer can justify a pause
MIX_GAP_POINTS=Decimal(5)           # T12: over or under target by at least this many points
MAX_REDIRECT_PERCENT=50             # T13
SAFE_WINDOW_MONTHS=36               # T15: equity money must not be needed sooner than this
TRANCHES=6                          # T16
MAX_MOVES=2                         # T19 (shared with the fund-path moves already on the cards)
ROUND_TO=500                        # raises and cuts are rounded up to this many rupees, then held inside their caps
REVIEW_MONTHS_CONCERN=3; REVIEW_MONTHS_OTHER=6
MIX_SUM_TOLERANCE=Decimal("0.5")    # a typed target mix must add up to 100, give or take this
CASH_DATE_MAX_AGE_DAYS=7            # same freshness rule as the saved research plan's cash date
GOAL_MIN_MONTHS=12; GOAL_MAX_MONTHS=480   # rung 2 needs a goal at least a year away; the planner limit is 40 years

# --- every word shown to the owner lives here (English only) ---
ADD_NUMBERS="Add your numbers to see this."
NO_SIP="You have no confirmed SIP recorded, so there is nothing to change."
SIP_UNCONFIRMED="Please confirm your SIP dates first; one of your SIPs has an unconfirmed schedule."
NO_COSTS="The cost figures were not supplied, so this step is not shown."
MANDATE_NEEDED="Save your cash and reserve in the research plan, with a cash date from the last 7 days, to see this."
GOAL_RANGE="Your goal date must be no more than 40 years away for this step."
TOO_SOON="Your goal is too soon for a SIP to help."
WEIGHT_MISSING="We cannot tell how much of your portfolio each fund is, so we cannot choose a fund for you."
NO_ELIGIBLE="No fund you hold is Strong or Steady with an active SIP, so we do not name one."
def set_aside_line(amount):return f"Already set aside for this goal: Rs {amount} (you typed this in)." if amount is not None else "Already set aside for this goal: Rs 0, because you did not enter an amount."
NO_SALE="No units are redeemed, so there is no exit load and no tax."
PAUSE_COST="No units are redeemed, so there is no exit load and no tax. You simply stop adding for a while."
SOURCE_NUMBERS="Numbers you typed in this session (not stored)"
SOURCE_GOAL="ATLAS goal planner, using the return you typed in"
SOURCE_REVIEW="Your latest portfolio review (fund health, SIPs, mix)"
RUNG_LABELS=["Keep going","Raise SIP","Lower SIP","Pause SIP","Redirect future SIP","Stage a lump sum","Worth reviewing a move"]
RUNG7_OFF="tax cannot be estimated for funds yet"
CAP_NOTE="Also noticed. We will look at this again at your next review."
NOT_NEEDED="Nothing to change here."

def _rs(n:Decimal)->str:
    return str(int(n.to_integral_value(rounding=ROUND_FLOOR)))
def raise_headline(fund,amount):return f"Adding Rs {amount} a month to {fund} may help close the gap to your goal."
def lower_headline(fund,amount):return f"Lowering your {fund} SIP by Rs {amount} a month may feel easier on your budget."
def pause_headline(fund,need,when,months):return f"You will need Rs {need} by {when}, so pausing your {fund} SIP for {months} months may help."
def stage_headline(fund,lump,parts,part):return f"Splitting your Rs {lump} into {parts} monthly parts of about Rs {part}, into {fund}, is a calm way in."
def short_category(label:str)->str:
    """'Open Ended Schemes(Equity Scheme - Large Cap Fund)' reads as 'Large Cap Fund'."""
    m=re.search(r"\(([^()]*)\)\s*$",label)
    inner=m.group(1) if m else label
    return inner.split(" - ",1)[1] if " - " in inner else inner
def mix_headline(fund,to,over,under):return f"Your {short_category(over)} holdings sit a bit above your target and {short_category(under)} a bit below, so you could send part of your {fund} SIP to {to}, a fund you already hold."
def stamp_line(amount,duty,percent):return f"Stamp duty on each new payment is {percent} percent, about Rs {duty} on Rs {amount}."
def do_nothing_raise(gap):return f"If you change nothing, your SIPs stay as they are and the gap to your goal stays about Rs {gap}."
def do_nothing_lower(strained):return "If you change nothing, your SIPs stay as they are and your budget stays tight." if strained else "If you change nothing, your SIPs stay as they are and your emergency savings stay thin."
def do_nothing_pause(need):return f"If you change nothing, your SIP keeps going, and you may need other money for the Rs {need}."
def do_nothing_stage(lump):return f"If you change nothing, the Rs {lump} stays as cash."
def do_nothing_mix(fund):return f"If you change nothing, your {fund} SIP keeps going as it does now."
WOULD_CHANGE_RAISE=["Your monthly budget or emergency savings changing.","Your goal amount or date changing."]
WOULD_CHANGE_LOWER=["Your monthly budget easing or your emergency savings growing.","Your goal getting much closer with a large gap."]
WOULD_CHANGE_PAUSE=["The cash need moving later or becoming smaller.","More cash being saved in your plan."]
WOULD_CHANGE_STAGE=["Needing the money sooner than 3 years.","Your cash falling below the reserve you set."]
WOULD_CHANGE_MIX=["Your target mix changing.","The funds catching up or falling behind at the next review."]

class _S(BaseModel):
    model_config=ConfigDict(extra="forbid",allow_inf_nan=False)
class SessionInputs(_S):
    monthly_investable:Decimal|None=Field(default=None,ge=0,le=1_000_000_000)
    monthly_expenses:Decimal|None=Field(default=None,ge=0,le=1_000_000_000)
    emergency_savings:Decimal|None=Field(default=None,ge=0,le=100_000_000_000)
    goal_target_amount:Decimal|None=Field(default=None,gt=0,le=100_000_000_000)
    goal_date:date|None=None
    goal_set_aside:Decimal|None=Field(default=None,ge=0,le=100_000_000_000)
    assumed_return_pct:Decimal|None=Field(default=None,ge=0,le=30)
    cash_need_amount:Decimal|None=Field(default=None,ge=0,le=100_000_000_000)
    cash_need_date:date|None=None
    lump_sum:Decimal|None=Field(default=None,ge=0,le=100_000_000_000)
    lump_needed_date:date|None=None
    target_mix:dict[str,Decimal]|None=None
class FundFact(_S):
    scheme_code:str=Field(pattern=r"^[1-9][0-9]{5,8}$")
    name:str=Field(min_length=1,max_length=80,pattern=r"^[A-Za-z0-9 &()'-]+$")
    category:str|None=Field(default=None,max_length=200,pattern=r"^[A-Za-z0-9 &()'.,/-]+$")
    weight_percent:Decimal|None=Field(default=None,ge=0,le=100)
    tag:Literal["STRONG","STEADY","WATCH","FADING","TOO_EARLY","UNKNOWN"]
    held_ok:bool
    sip_monthly:Decimal|None=Field(default=None,ge=0,le=1_000_000_000)
    sip_confirmed:bool=False
class CategoryWeight(_S):
    label:str=Field(min_length=1,max_length=200,pattern=r"^[A-Za-z0-9 &()'.,/-]+$")
    weight_percent:Decimal=Field(ge=0,le=100)
class Mandate(_S):
    cash:Decimal=Field(ge=0,le=100_000_000_000)
    reserve:Decimal=Field(ge=0,le=100_000_000_000)
    cash_date:date
    valid_through:date
    consent:bool
class ExistingMove(_S):
    scheme_code:str=Field(pattern=r"^[1-9][0-9]{5,8}$")
    rung:int=Field(ge=1,le=7)
class SessionRequest(_S):
    inputs:SessionInputs
    funds:list[FundFact]=Field(default_factory=list,max_length=200)
    category_weights:list[CategoryWeight]=Field(default_factory=list,max_length=60)
    mandate:Mandate|None=None
    stamp_duty_percent:Decimal|None=Field(default=None,gt=0,le=5)
    existing_moves:list[ExistingMove]=Field(default_factory=list,max_length=20)

def add_months(d:date,n:int)->date:
    m=d.month-1+n;y=d.year+m//12;m=m%12+1
    return date(y,m,min(d.day,calendar.monthrange(y,m)[1]))
def whole_months(today:date,d:date)->int:
    n=(d.year-today.year)*12+d.month-today.month
    return n-1 if d.day<today.day else n
def ceil_to(x:Decimal,unit:int)->Decimal:
    return (x/unit).to_integral_value(rounding=ROUND_CEILING)*unit
def _floor(x:Decimal)->Decimal:return x.to_integral_value(rounding=ROUND_FLOOR)
def _duty(amount:Decimal,percent:Decimal)->str:
    return str((amount*percent/100).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP))
def mandate_ok(m:Mandate|None,today:date)->bool:
    """Same tests as the saved research plan: consent, reserve within cash, cash date within 7 days, not expired."""
    return (m is not None and m.consent and m.reserve<=m.cash and m.cash_date<=today
            and m.cash_date>=today-timedelta(days=CASH_DATE_MAX_AGE_DAYS) and today<=m.valid_through<=add_months(today,12))

def _cell(rung,cell,state,text,move=None):return {"rung":rung,"cell":cell,"state":state,"text":text,"move":move}
def _disabled(rung,cell,text=ADD_NUMBERS):return _cell(rung,cell,"DISABLED",text)
def _no(rung,cell,text):return _cell(rung,cell,"DOES_NOT_APPLY",text)

def _sips(funds):
    """(total confirmed SIP, any unconfirmed SIP, funds with a confirmed SIP). Unknown means no SIP, never a guess."""
    unconfirmed=any((f.sip_monthly or 0)>0 and not f.sip_confirmed for f in funds)
    live=[f for f in funds if (f.sip_monthly or 0)>0 and f.sip_confirmed]
    return sum((f.sip_monthly for f in live),Decimal(0)),unconfirmed,live
def _rank(f:FundFact):
    return (0 if f.tag in("WATCH","FADING") else 1,-(f.sip_monthly or 0),f.scheme_code)
def _target_rank(f:FundFact):
    return (0 if f.tag=="STRONG" else 1,-(f.sip_monthly or 0),f.scheme_code)

def _sources(today):
    d=today.isoformat()
    return [{"name":SOURCE_NUMBERS,"date":d},{"name":SOURCE_REVIEW,"date":d}]

def _project(target:Decimal,months:int,annual_pct:Decimal,sip:Decimal,set_aside:Decimal):
    """Exact-month goal arithmetic with the same convention as the goal planner (payment at the start of each month,
    effective monthly rate from the yearly rate, no step-up). Returns (shortfall, extra monthly SIP needed). Never stored."""
    rate=(Decimal(1)+annual_pct/Decimal(100))**(Decimal(1)/Decimal(12))-Decimal(1)
    growth=(Decimal(1)+rate)**months                                   # what one rupee set aside grows to
    annuity=sum(((Decimal(1)+rate)**k for k in range(1,months+1)),Decimal(0))   # what Rs 1 a month grows to
    value=lambda monthly:monthly*annuity+set_aside*growth
    shortfall=max(Decimal(0),target-value(sip))
    required=max(Decimal(0),((target-set_aside*growth)/annuity)).to_integral_value(rounding=ROUND_CEILING)
    for _ in range(3):
        if value(required)>=target:break
        required+=1
    return shortfall,max(Decimal(0),required-sip)

def _goal(inp:SessionInputs,total_sip:Decimal,today:date,allow_short=False):
    """Shortfall from exact months, or (None, reason). Rung 2 needs a goal at least 12 months away; the trade-off check
    for lowering a SIP also works on a nearer goal."""
    if inp.goal_target_amount is None or inp.goal_date is None or inp.assumed_return_pct is None:return None,"MISSING"
    months=whole_months(today,inp.goal_date)
    if inp.goal_date<=today or months<1:return None,"SOON"
    if months<GOAL_MIN_MONTHS and not allow_short:return None,"SOON"
    if months>GOAL_MAX_MONTHS:return None,"RANGE"
    aside=inp.goal_set_aside if inp.goal_set_aside is not None else Decimal(0)
    shortfall,extra=_project(inp.goal_target_amount,months,inp.assumed_return_pct,total_sip,aside)
    return {"shortfall":shortfall,"percent":shortfall*100/inp.goal_target_amount,"extra":extra,"months":months,"set_aside":inp.goal_set_aside},None

def rung2(req,today):
    i=req.inputs
    need=[i.goal_target_amount,i.goal_date,i.assumed_return_pct,i.monthly_investable,i.monthly_expenses,i.emergency_savings]
    if any(x is None for x in need) or not i.monthly_expenses or not i.monthly_investable:return _disabled(2,"2-E")
    total,unconfirmed,live=_sips(req.funds)
    if unconfirmed:return _disabled(2,"2-E",SIP_UNCONFIRMED)
    if total<=0:return _disabled(2,"2-E",NO_SIP)
    if req.stamp_duty_percent is None:return _disabled(2,"2-E",NO_COSTS)
    goal,why=_goal(i,total,today)
    if goal is None:return _disabled(2,"2-G",TOO_SOON if why=="SOON" else GOAL_RANGE)
    cushion=i.emergency_savings/i.monthly_expenses
    strained=total*100>BUDGET_STRAIN_PERCENT*i.monthly_investable
    if strained:return _no(2,"2-B","Your SIPs already take most of your monthly money, so we do not suggest raising them.")
    if cushion<CUSHION_MONTHS:return _no(2,"2-D","Your emergency savings are thin, so a raise is not suggested before they grow.")
    if goal["percent"]<GOAL_GAP_PERCENT:return _no(2,"2-C","Your goal is close enough on track that no change is needed.")
    room=_floor(i.monthly_investable*BUDGET_STRAIN_PERCENT/100-total)
    pool=[f for f in live if f.held_ok]
    if not pool:return _disabled(2,"2-E",NO_ELIGIBLE)
    fund=sorted(pool,key=_target_rank)[0]
    cap=_floor(fund.sip_monthly*MAX_CHANGE_PERCENT/100)
    hard=min(cap,room)
    amount=min(ceil_to(min(goal["extra"],hard),ROUND_TO),hard) if hard>0 else Decimal(0)
    if amount<1:return _no(2,"2-F","The raise that fits your budget would be too small to suggest.")
    new_total=total+amount
    review=add_months(today,REVIEW_MONTHS_OTHER).isoformat()
    a=_rs(amount)
    move={"rung":2,"cell":"2-A","kind":"RAISE_SIP","scheme_code":fund.scheme_code,"fund_name":fund.name,"tag":fund.tag,"sip":str(fund.sip_monthly),
        "headline":raise_headline(fund.name,a),"amount":a,"review_on":review,
        "costs":[stamp_line(a,_duty(amount,req.stamp_duty_percent),str(req.stamp_duty_percent)),NO_SALE],
        "do_nothing":do_nothing_raise(_rs(goal["shortfall"])),"what_would_change_our_view":WOULD_CHANGE_RAISE,
        "numbers":[f"Goal shortfall: Rs {_rs(goal['shortfall'])}, about {goal['percent'].quantize(Decimal('0.1'))} percent of your target.",
                   f"Raise needed to close it: about Rs {_rs(goal['extra'])} a month. We suggest at most {MAX_CHANGE_PERCENT} percent of one SIP and what fits your budget.",
                   f"Total SIPs after the raise: Rs {_rs(new_total)}, {(new_total*100/i.monthly_investable).quantize(Decimal('0.1'))} percent of your monthly amount (limit {BUDGET_STRAIN_PERCENT} percent).",
                   f"Emergency savings cover {cushion.quantize(Decimal('0.1'))} months of expenses (we look for at least {CUSHION_MONTHS}).",set_aside_line(None if goal["set_aside"] is None else _rs(goal["set_aside"]))],
        "sources":_sources(today)+[{"name":SOURCE_GOAL,"date":today.isoformat()}]}
    return _cell(2,"2-A","APPLIES",move["headline"],move)

def rung3(req,today):
    i=req.inputs
    if any(x is None for x in (i.monthly_investable,i.monthly_expenses,i.emergency_savings)) or not i.monthly_expenses or not i.monthly_investable:return _disabled(3,"3-C")
    total,unconfirmed,live=_sips(req.funds)
    if unconfirmed:return _disabled(3,"3-C",SIP_UNCONFIRMED)
    if total<=0:return _disabled(3,"3-C",NO_SIP)
    cushion=i.emergency_savings/i.monthly_expenses
    strained=total*100>BUDGET_STRAIN_PERCENT*i.monthly_investable
    thin=cushion<CUSHION_MONTHS
    if not strained and not thin:return _no(3,"3-D","Your budget and emergency savings look comfortable, so no cut is suggested.")
    goal,_=_goal(i,total,today,allow_short=True)
    if goal is not None and goal["months"]<=GOAL_CLOSE_MONTHS and goal["percent"]>=GOAL_GAP_PERCENT:
        return _no(3,"3-B","Your goal is close and still some way off, so lowering your SIP would widen the gap. We suggest no change; this is a trade-off for you to weigh.")
    fund=sorted(live,key=_rank)[0]
    cap=_floor(fund.sip_monthly*MAX_CHANGE_PERCENT/100)
    need=(total-i.monthly_investable*BUDGET_STRAIN_PERCENT/100).to_integral_value(rounding=ROUND_CEILING) if strained else cap
    amount=min(ceil_to(min(cap,need),ROUND_TO),cap)
    if amount<1:return _no(3,"3-E","The cut that fits would be too small to suggest.")
    a=_rs(amount);review=add_months(today,REVIEW_MONTHS_CONCERN if fund.tag in("WATCH","FADING") else REVIEW_MONTHS_OTHER).isoformat()
    move={"rung":3,"cell":"3-A","kind":"LOWER_SIP","scheme_code":fund.scheme_code,"fund_name":fund.name,"tag":fund.tag,"sip":str(fund.sip_monthly),
        "headline":lower_headline(fund.name,a),"amount":a,"review_on":review,"costs":[NO_SALE],
        "do_nothing":do_nothing_lower(strained),"what_would_change_our_view":WOULD_CHANGE_LOWER,
        "numbers":[f"Total SIPs: Rs {_rs(total)}, {(total*100/i.monthly_investable).quantize(Decimal('0.1'))} percent of your monthly amount (limit {BUDGET_STRAIN_PERCENT} percent).",
                   f"Emergency savings cover {cushion.quantize(Decimal('0.1'))} months of expenses (we look for at least {CUSHION_MONTHS}).",
                   f"A cut is at most {MAX_CHANGE_PERCENT} percent of one SIP, so Rs {a} of Rs {_rs(fund.sip_monthly)}."]+([] if goal is None else [f"Goal shortfall: Rs {_rs(goal['shortfall'])}. "+set_aside_line(None if goal["set_aside"] is None else _rs(goal["set_aside"]))]),
        "sources":_sources(today)}
    return _cell(3,"3-A","APPLIES",move["headline"],move)

def rung4(req,today):
    i=req.inputs
    if i.cash_need_amount is None or i.cash_need_date is None or i.cash_need_amount<=0 or i.cash_need_date<today:return _disabled(4,"4-D")
    if not mandate_ok(req.mandate,today):return _disabled(4,"4-D",MANDATE_NEEDED)
    if i.cash_need_date>add_months(today,NEED_WINDOW_MONTHS):return _no(4,"4-B","Your cash need is more than 12 months away, so pausing is not suggested.")
    spare=req.mandate.cash-req.mandate.reserve
    if spare>=i.cash_need_amount:return _no(4,"4-B","Your cash above your reserve already covers this need.")
    total,unconfirmed,live=_sips(req.funds)
    if unconfirmed:return _disabled(4,"4-D",SIP_UNCONFIRMED)
    if total<=0:return _no(4,"4-E",NO_SIP)
    n=1
    while add_months(today,n)<i.cash_need_date:n+=1
    months=min(MAX_PAUSE_MONTHS,n)
    fund=sorted(live,key=_rank)[0]
    restart=add_months(today,months).isoformat()
    need=_rs(i.cash_need_amount);frees=fund.sip_monthly*months;short=i.cash_need_amount-spare
    move={"rung":4,"cell":"4-A","kind":"PAUSE_SIP","scheme_code":fund.scheme_code,"fund_name":fund.name,"tag":fund.tag,"sip":str(fund.sip_monthly),
        "headline":pause_headline(fund.name,need,i.cash_need_date.isoformat(),months),"amount":_rs(fund.sip_monthly),"pause_months":months,"restart_on":restart,"review_on":restart,
        "costs":[PAUSE_COST],"do_nothing":do_nothing_pause(need),"what_would_change_our_view":WOULD_CHANGE_PAUSE,
        "numbers":[f"Cash above your reserve: Rs {_rs(spare)}. The need is Rs {need}, so about Rs {_rs(short)} is missing.",
                   f"Pausing for {months} months keeps about Rs {_rs(frees)} of SIP money in cash. That {'covers' if frees>=short else 'covers part of'} the gap.",
                   f"We suggest at most {MAX_PAUSE_MONTHS} months. Restart on {restart}."],
        "sources":_sources(today)}
    return _cell(4,"4-A","APPLIES",move["headline"],move)

def _underweight_order(req):
    """Categories under target, most under first. Empty when no valid target mix is present."""
    gaps=_gaps(req)
    return [] if gaps is None else [c for c,g in sorted(gaps.items(),key=lambda kv:(kv[1],kv[0])) if g<0]
def _gaps(req):
    mix=req.inputs.target_mix
    if not mix:return None
    known={c.label:c.weight_percent for c in req.category_weights if c.label not in("Unknown","Not classified")}
    if not known or any(k not in known for k in mix):return None
    if abs(sum(mix.values())-100)>MIX_SUM_TOLERANCE or any(v<0 or v>100 for v in mix.values()):return None
    return {k:known.get(k,Decimal(0))-mix.get(k,Decimal(0)) for k in set(known)|set(mix)}

def rung5_mix(req,today):
    if not req.inputs.target_mix:return _disabled(5,"5-F","Add your target mix to see this.")
    gaps=_gaps(req)
    if gaps is None:return _disabled(5,"5-F","Your target mix must use the fund types shown and add up to 100.")
    if req.stamp_duty_percent is None:return _disabled(5,"5-F",NO_COSTS)
    over=max(gaps.items(),key=lambda kv:(kv[1],kv[0]));under=min(gaps.items(),key=lambda kv:(kv[1],kv[0]))
    if over[1]<MIX_GAP_POINTS or under[1]>-MIX_GAP_POINTS:return _no(5,"5-E","Your mix is within a few points of your target, so no change is suggested.")
    total,unconfirmed,live=_sips(req.funds)
    if unconfirmed:return _disabled(5,"5-F",SIP_UNCONFIRMED)
    sources=sorted([f for f in live if f.category==over[0]],key=_rank)
    if not sources:return _no(5,"5-G","You have no active SIP in the type that sits above your target.")
    targets=sorted([f for f in req.funds if f.held_ok and f.category==under[0] and f.scheme_code!=sources[0].scheme_code],key=_target_rank)
    if not targets:return _no(5,"5-C","No fund you hold in the type below your target is Strong or Steady, so we do not name a fund.")
    src,dst=sources[0],targets[0]
    amount=_floor(src.sip_monthly*MAX_REDIRECT_PERCENT/100)
    if amount<1:return _no(5,"5-H","Half of that SIP is below one rupee, so there is nothing to redirect.")
    a=_rs(amount);review=add_months(today,REVIEW_MONTHS_CONCERN if src.tag in("WATCH","FADING") else REVIEW_MONTHS_OTHER).isoformat()
    move={"rung":5,"cell":"5-B","kind":"REDIRECT_FUTURE_SIP_MIX","scheme_code":src.scheme_code,"fund_name":src.name,"tag":src.tag,"sip":str(src.sip_monthly),
        "to_scheme_code":dst.scheme_code,"to_fund_name":dst.name,"from_category":over[0],"to_category":under[0],
        "headline":mix_headline(src.name,dst.name,over[0],under[0]),"amount":a,"review_on":review,
        "costs":[stamp_line(a,_duty(amount,req.stamp_duty_percent),str(req.stamp_duty_percent)),NO_SALE],
        "do_nothing":do_nothing_mix(src.name),"what_would_change_our_view":WOULD_CHANGE_MIX,
        "numbers":[f"{short_category(over[0])}: {(over[1]+req.inputs.target_mix.get(over[0],Decimal(0))).quantize(Decimal('0.1'))} percent now, target {req.inputs.target_mix.get(over[0],Decimal(0))} percent.",
                   f"{short_category(under[0])}: {(under[1]+req.inputs.target_mix.get(under[0],Decimal(0))).quantize(Decimal('0.1'))} percent now, target {req.inputs.target_mix.get(under[0],Decimal(0))} percent.",
                   f"We suggest at most {MAX_REDIRECT_PERCENT} percent of one SIP, so Rs {a} of Rs {_rs(src.sip_monthly)}."],
        "sources":_sources(today)}
    return _cell(5,"5-B","APPLIES",move["headline"],move)

def rung6(req,today):
    i=req.inputs
    if i.lump_sum is None or i.lump_needed_date is None or i.lump_sum<=0 or i.lump_needed_date<today:return _disabled(6,"6-E")
    if not mandate_ok(req.mandate,today):return _disabled(6,"6-E",MANDATE_NEEDED)
    if req.stamp_duty_percent is None:return _disabled(6,"6-E",NO_COSTS)
    if i.lump_needed_date<add_months(today,SAFE_WINDOW_MONTHS):return _no(6,"6-B","You may need this money within 3 years, which is outside the safe window for fund investing, so we suggest nothing.")
    if req.mandate.cash-i.lump_sum<req.mandate.reserve:return _no(6,"6-C","Investing this would take your cash below the reserve you set, so it is not suggested.")
    held=[f for f in req.funds if f.held_ok]
    if not held:return _no(6,"6-D","No fund you hold is Strong or Steady, so we do not name one.")
    pick=None
    for cat in _underweight_order(req):
        pool=sorted([f for f in held if f.category==cat],key=_target_rank)
        if pool:pick=pool[0];break
    if pick is None:
        weighed=[f for f in held if f.weight_percent is not None]       # no mix: the held fund that is the smallest part of the portfolio
        if not weighed:return _disabled(6,"6-E",WEIGHT_MISSING)
        pick=sorted(weighed,key=lambda f:(f.weight_percent,f.scheme_code))[0]
    part=_floor(i.lump_sum/TRANCHES)
    if part<1:return _no(6,"6-F","The monthly parts would be under one rupee, so nothing is suggested.")
    p=_rs(part);lump=_rs(i.lump_sum);review=add_months(today,REVIEW_MONTHS_OTHER).isoformat()
    move={"rung":6,"cell":"6-A","kind":"STAGE_LUMP_SUM","scheme_code":pick.scheme_code,"fund_name":pick.name,"tag":pick.tag,"sip":str(pick.sip_monthly or 0),
        "headline":stage_headline(pick.name,lump,TRANCHES,p),"amount":p,"parts":TRANCHES,"review_on":review,
        "costs":[stamp_line(p,_duty(part,req.stamp_duty_percent),str(req.stamp_duty_percent)),NO_SALE],
        "do_nothing":do_nothing_stage(lump),"what_would_change_our_view":WOULD_CHANGE_STAGE,
        "numbers":[f"Cash after investing: Rs {_rs(req.mandate.cash-i.lump_sum)}; your reserve is Rs {_rs(req.mandate.reserve)}.",
                   f"{TRANCHES} equal monthly parts; the last part also takes any rupees left over.",
                   "With a target mix we start with the fund type furthest below it; without one we start with the fund you already hold that is the smallest part of your portfolio."],
        "sources":_sources(today)}
    return _cell(6,"6-A","APPLIES",move["headline"],move)

def assess(req:SessionRequest,today:date)->dict:
    cells=[rung2(req,today),rung3(req,today),rung4(req,today),rung5_mix(req,today),rung6(req,today)]
    tag_of={f.scheme_code:f.tag for f in req.funds}
    sip_of={f.scheme_code:f.sip_monthly or Decimal(0) for f in req.funds}
    cands=[]
    for c in cells:
        m=c["move"]
        if m:cands.append(((m["rung"],0 if m["tag"]=="FADING" else 1,-Decimal(m["sip"]),"S"+m["scheme_code"]),("session",m)))
    for e in req.existing_moves:
        cands.append(((e.rung,0 if tag_of.get(e.scheme_code)=="FADING" else 1,-sip_of.get(e.scheme_code,Decimal(0)),"E"+e.scheme_code),("existing",e.scheme_code)))
    cands.sort(key=lambda x:x[0])
    top=cands[:MAX_MOVES];rest=cands[MAX_MOVES:]
    shown=[m for _,(k,m) in top if k=="session"]
    also=[{"rung":m["rung"],"scheme_code":m["scheme_code"],"text":CAP_NOTE} for _,(k,m) in rest if k=="session"]
    suppressed=[code for _,(k,code) in rest if k=="existing"]
    shown_rungs={m["rung"] for m in shown}|{e.rung for e in req.existing_moves if e.scheme_code not in suppressed}
    ladder=[]
    by_rung={c["rung"]:c for c in cells}
    for n in range(1,8):
        if n==7:state="OFF";reason=RUNG7_OFF
        elif n==1:state="CURRENT" if not shown_rungs else "NOT_NOW";reason=None
        elif n in shown_rungs:state="CURRENT";reason=None
        elif n in by_rung and by_rung[n]["state"]=="DISABLED":state="NEEDS_YOUR_NUMBERS";reason=by_rung[n]["text"]
        else:state="NOT_NOW";reason=by_rung[n]["text"] if n in by_rung else None
        ladder.append({"rung":n,"label":RUNG_LABELS[n-1],"state":state,**({"reason":reason} if reason else {})})
    return {"version":VERSION,"stored":False,"cells":[{k:v for k,v in c.items() if k!="move"} for c in cells],
            "moves":shown,"also_noticed":also,"suppressed_existing":suppressed,"cap_note":CAP_NOTE,"ladder":ladder,
            "notice":"Research and education, not personalised investment advice. Your typed numbers are used for this answer only and are not stored."}
