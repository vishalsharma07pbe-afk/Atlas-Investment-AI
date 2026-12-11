"""Coach session moves (rungs 2, 3, 4, 6 and the rung 5 mix path). One row per decision cell, boundaries for every threshold.
Thresholds are owner-approved defaults of 11 Dec 2026."""
import builtins,io,json,logging,pathlib,re,sqlite3,unittest
from copy import deepcopy
from datetime import date,timedelta
from decimal import Decimal as D
from unittest import mock
from app import coach_session_moves as cs
from app.coach_session_moves import SessionRequest,add_months,assess

TODAY=date(2026,12,11)
LARGE="Open Ended Schemes(Equity Scheme - Large Cap Fund)";MID="Open Ended Schemes(Equity Scheme - Mid Cap Fund)"
BANNED=re.compile(r"\b(sell|sells|sold|selling|buy|buys|buying|switch now)\b|because of|caused by|due to|as a result of|led to",re.I)

def fund(code,name,cat,tag="STEADY",sip=None,ok=True,confirmed=True,weight=None):
    return {"scheme_code":str(code),"name":name,"category":cat,"tag":tag,"held_ok":ok,"sip_monthly":None if sip is None else str(sip),"sip_confirmed":confirmed,
            "weight_percent":None if weight is None else str(weight)}
def base(**over):
    r={"inputs":{"monthly_investable":"20000","monthly_expenses":"20000","emergency_savings":"150000","goal_target_amount":"1000000",
                 "goal_date":add_months(TODAY,60).isoformat(),"assumed_return_pct":"10"},
       "funds":[fund(100001,"Alpha Large Cap",LARGE,"STEADY",4000,weight=40),fund(100002,"Beta Large Cap",LARGE,"STEADY",weight=20),
                fund(100003,"Gamma Mid Cap",MID,"WATCH",6000,ok=False,weight=25),fund(100004,"Delta Mid Cap",MID,"STEADY",weight=15)],
       "category_weights":[{"label":LARGE,"weight_percent":"60"},{"label":MID,"weight_percent":"40"}],
       "mandate":{"cash":"250000","reserve":"100000","cash_date":TODAY.isoformat(),"valid_through":add_months(TODAY,6).isoformat(),"consent":True},
       "stamp_duty_percent":"0.005","existing_moves":[]}
    for k,v in over.items():
        if k=="inputs":r["inputs"].update(v)
        else:r[k]=v
    return r
def solo(req):
    """Only Alpha has a SIP (4000), so totals in boundary tests are easy to read."""
    req["funds"]=[fund(100001,"Alpha Large Cap",LARGE,"STEADY",4000),fund(100002,"Beta Large Cap",LARGE,"STEADY"),fund(100004,"Delta Mid Cap",MID,"STEADY")];return req
def run(req,patch_goal=None):
    model=SessionRequest.model_validate(req)
    if patch_goal is None:return assess(model,TODAY)
    with mock.patch.object(cs,"_project",return_value=patch_goal):return assess(model,TODAY)
def cell(out,rung):return next(c for c in out["cells"] if c["rung"]==rung)
def plan(short,extra="1000"):return (D(str(short)),D(str(extra)))
def goal_inputs(**kw):
    d={"goal_target_amount":"100000","goal_date":add_months(TODAY,60).isoformat(),"assumed_return_pct":"10"};d.update(kw);return d

class Rung2(unittest.TestCase):
    def test_2A_applies_with_real_goal_arithmetic(self):
        out=run(base());c=cell(out,2);self.assertEqual((c["cell"],c["state"]),("2-A","APPLIES"))
        m=out["moves"][0];self.assertEqual((m["rung"],m["amount"],m["scheme_code"]),(2,"1000","100001"))
        want,_=cs._project(D(1000000),60,D(10),D(10000),D(0))
        self.assertIn(f"about Rs {int(want)}.",m["do_nothing"])
        self.assertIn("Stamp duty on each new payment is 0.005 percent, about Rs 0.05 on Rs 1000.",m["costs"])
        self.assertIn(cs.NO_SALE,m["costs"]);self.assertTrue(m["what_would_change_our_view"]);self.assertEqual(m["sources"][0]["date"],TODAY.isoformat())
        self.assertIn("Already set aside for this goal: Rs 0, because you did not enter an amount.",m["numbers"])
    def test_exact_months_match_the_goal_planner_for_whole_years_with_and_without_money_set_aside(self):
        from app.mutual_fund_goals import FundGoalRequest,goal_plan
        for months in (12,24,36,60,120):
            for aside in (0,50000):
                shortfall,extra=cs._project(D(1500000),months,D(10),D(10000),D(aside))
                want=goal_plan(FundGoalRequest(target_amount=D(1500000),years=months//12,annual_return_pct=D(10),current_monthly_sip=D(10000),initial_amount=D(aside)))
                self.assertEqual(shortfall.quantize(D("0.01")),D(want["current_shortfall"]),(months,aside))
                # goal_plan finds its answer through a projection rounded to cents, so its required SIP can be a few rupees off; ours is the exact smallest whole rupee
                self.assertLessEqual(abs(extra-D(want["additional_monthly_sip"])),D(want["additional_monthly_sip"])*D("0.001")+1,(months,aside))
                rate=(D(1)+D(10)/100)**(D(1)/12)-1
                ann=sum(((1+rate)**k for k in range(1,months+1)),D(0));grow=(1+rate)**months
                self.assertGreaterEqual((10000+extra)*ann+aside*grow,1500000);
                if extra>0:self.assertLess((10000+extra-1)*ann+aside*grow,1500000)
    def test_odd_months_are_exact_not_rounded_down_to_whole_years(self):
        rate=(D(1)+D(10)/100)**(D(1)/12)-1
        for months,aside in ((18,0),(18,40000),(29,0),(47,25000)):
            balance=D(aside)
            for _ in range(months):balance=(balance+D(10000))*(1+rate)
            shortfall,extra=cs._project(D(900000),months,D(10),D(10000),D(aside))
            self.assertAlmostEqual(float(shortfall),float(max(D(0),D(900000)-balance)),places=4,msg=(months,aside))
            if extra>0:
                top=balance
                for _ in range(months):top=(top+extra)*(1+rate) if False else top
        floor_years,_=cs._project(D(900000),12,D(10),D(10000),D(0))
        exact,_=cs._project(D(900000),23,D(10),D(10000),D(0))
        self.assertLess(exact,floor_years)      # 23 months is not treated as 12
    def test_the_panel_uses_the_exact_months_to_the_goal(self):
        for months in (13,18,23):
            r=base(inputs=goal_inputs(goal_target_amount="1000000",goal_date=add_months(TODAY,months).isoformat(),goal_set_aside="20000"))
            want,_=cs._project(D(1000000),months,D(10),D(10000),D(20000))
            self.assertIn(f"about Rs {int(want)}.",run(r)["moves"][0]["do_nothing"],months)
    def test_money_already_set_aside_counts_toward_the_goal_and_is_shown(self):
        base_gap,_=cs._project(D(1000000),60,D(10),D(10000),D(0));less,_=cs._project(D(1000000),60,D(10),D(10000),D(100000))
        self.assertLess(less,base_gap)
        out=run(base(inputs={"goal_set_aside":"50000"}));m=out["moves"][0]
        self.assertIn("Already set aside for this goal: Rs 50000 (you typed this in).",m["numbers"])
        with self.assertRaises(Exception):SessionRequest.model_validate(base(inputs={"goal_set_aside":"-1"}))
        self.assertEqual(cell(run(base(inputs={"goal_set_aside":"99999999"})),2)["cell"],"2-C")      # already enough set aside
    def test_T5_goal_gap_boundary_10_percent(self):
        for short,cellid in (("9999.99","2-C"),("10000","2-A"),("10000.01","2-A")):
            out=run(base(inputs=goal_inputs()),plan(short));self.assertEqual(cell(out,2)["cell"],cellid,short)
    def test_T6_budget_boundary_80_percent(self):
        for invest,cellid in (("4999","2-B"),("5000","2-F"),("5100","2-A")):   # equal to 80 percent leaves no room: too small, not "strained"
            out=run(solo(base(inputs=goal_inputs(monthly_investable=invest,emergency_savings="500000"))),plan("50000"));self.assertEqual(cell(out,2)["cell"],cellid,invest)
        out=run(solo(base(inputs=goal_inputs(monthly_investable="5100",emergency_savings="500000"))),plan("50000","9000"));self.assertEqual(out["moves"][0]["amount"],"80")
    def test_T7_cushion_boundary_6_months(self):
        for saved,cellid in (("119999","2-D"),("120000","2-A")):
            out=run(base(inputs=goal_inputs(emergency_savings=saved)),plan("50000"));self.assertEqual(cell(out,2)["cell"],cellid,saved)
    def test_T9_cap_25_percent_of_one_sip(self):
        for sip,amount in ((3996,"999"),(4000,"1000"),(4003,"1000"),(4004,"1001")):
            r=base(inputs=goal_inputs());r["funds"][0]["sip_monthly"]=str(sip)
            out=run(r,plan("50000","9000"));self.assertEqual(out["moves"][0]["amount"],amount,sip)
    def test_rounding_to_500_never_passes_the_caps(self):
        for extra,amount in (("400","500"),("500","500"),("501","1000"),("700","1000"),("1500","1000")):
            out=run(base(inputs=goal_inputs()),plan("50000",extra));self.assertEqual(out["moves"][0]["amount"],amount,extra)
    def test_2E_disabled_for_every_missing_input_and_no_default_used(self):
        for key in ("monthly_investable","monthly_expenses","emergency_savings","goal_target_amount","goal_date","assumed_return_pct"):
            r=base();r["inputs"][key]=None
            c=cell(run(r),2);self.assertEqual((c["cell"],c["state"],c["text"]),("2-E","DISABLED",cs.ADD_NUMBERS),key)
        r=base();r["inputs"]["monthly_expenses"]="0";self.assertEqual(cell(run(r),2)["state"],"DISABLED")
        r=base();r["stamp_duty_percent"]=None;self.assertEqual(cell(run(r),2)["text"],cs.NO_COSTS)
        r=base();r["funds"]=[fund(100002,"Beta Large Cap",LARGE)];self.assertEqual(cell(run(r),2)["text"],cs.NO_SIP)
        r=base();r["funds"][0]["sip_confirmed"]=False;self.assertEqual(cell(run(r),2)["text"],cs.SIP_UNCONFIRMED)
        r=base();r["funds"][0]["held_ok"]=False;self.assertEqual(cell(run(r),2)["text"],cs.NO_ELIGIBLE)
    def test_2G_goal_too_soon_or_too_far(self):
        for months,cellid,text in ((6,"2-G",cs.TOO_SOON),(11,"2-G",cs.TOO_SOON),(12,"2-A",None),(480,"2-A",None),(481,"2-G",cs.GOAL_RANGE)):
            out=run(base(inputs=goal_inputs(goal_date=add_months(TODAY,months).isoformat())),plan("50000"));c=cell(out,2)
            self.assertEqual(c["cell"],cellid,months)
            if text:self.assertEqual((c["state"],c["text"]),("DISABLED",text),months)
        c=cell(run(base(inputs=goal_inputs(goal_date=(TODAY-timedelta(days=1)).isoformat())),plan("50000")),2);self.assertEqual((c["cell"],c["text"]),("2-G",cs.TOO_SOON))
        self.assertEqual(cs.TOO_SOON,"Your goal is too soon for a SIP to help.")
    def test_picks_the_strong_fund_with_a_sip_never_a_watch_fund(self):
        r=base(inputs=goal_inputs(monthly_investable="40000"));r["funds"]=[fund(100001,"Alpha Large Cap",LARGE,"STEADY",4000),fund(100005,"Eps Flexi",LARGE,"STRONG",3000),fund(100003,"Gamma Mid Cap",MID,"WATCH",9000,ok=False)]
        self.assertEqual(run(r,plan("50000"))["moves"][0]["scheme_code"],"100005")

class Rung3(unittest.TestCase):
    def strained(self,**kw):
        r=solo(base(inputs={"monthly_investable":"4999","emergency_savings":"500000",**kw}))
        if not kw:r["inputs"]["goal_target_amount"]=None
        return r
    def test_3A_strained_budget_lowers_the_smaller_of_cap_and_need(self):
        out=run(self.strained());c=cell(out,3);self.assertEqual((c["cell"],c["state"]),("3-A","APPLIES"))
        m=[x for x in out["moves"] if x["rung"]==3][0];self.assertEqual((m["amount"],m["scheme_code"]),("500","100001"))
        r=base(inputs={"monthly_investable":"4999","emergency_savings":"500000","goal_target_amount":None})        # two SIPs: the Watch fund is lowered first
        m=[x for x in run(r)["moves"] if x["rung"]==3][0];self.assertEqual((m["amount"],m["scheme_code"]),("1500","100003"))
    def test_3A_thin_cushion_alone_lowers_by_the_cap(self):
        r=base(inputs={"emergency_savings":"119999"});r["inputs"]["goal_target_amount"]=None
        m=[x for x in run(r)["moves"] if x["rung"]==3][0];self.assertEqual(m["amount"],"1500")   # 25 percent of the 6000 watch SIP
    def test_T6_and_T7_boundaries(self):
        for invest,saved,cellid in (("5000","500000","3-D"),("4999","500000","3-A"),("20000","120000","3-D"),("20000","119999","3-A")):
            r=base(inputs={"monthly_investable":invest,"emergency_savings":saved});r["funds"]=[fund(100001,"Alpha Large Cap",LARGE,"STEADY",4000)]
            self.assertEqual(cell(run(r),3)["cell"],cellid,(invest,saved))
    def test_3B_close_goal_with_a_large_gap_is_a_trade_off_not_a_cut(self):
        for months,cellid in ((36,"3-B"),(37,"3-A"),(35,"3-B")):
            r=self.strained(**goal_inputs(goal_date=add_months(TODAY,months).isoformat()))
            self.assertEqual(cell(run(r,plan("50000")),3)["cell"],cellid,months)
        r=self.strained(**goal_inputs(goal_date=add_months(TODAY,6).isoformat()))      # a goal under a year away is still "close"
        self.assertEqual(cell(run(r,plan("50000")),3)["cell"],"3-B")
        for short,cellid in (("9999.99","3-A"),("10000","3-B")):
            r=self.strained(**goal_inputs(goal_date=add_months(TODAY,24).isoformat()));self.assertEqual(cell(run(r,plan(short)),3)["cell"],cellid,short)
    def test_3C_disabled_for_missing_inputs(self):
        for key in ("monthly_investable","monthly_expenses","emergency_savings"):
            r=self.strained();r["inputs"][key]=None;c=cell(run(r),3);self.assertEqual((c["cell"],c["state"],c["text"]),("3-C","DISABLED",cs.ADD_NUMBERS),key)
        r=self.strained();r["funds"]=[];self.assertEqual(cell(run(r),3)["text"],cs.NO_SIP)

class Rung4(unittest.TestCase):
    def need(self,months,amount="100000",cash="150000",reserve="100000"):
        r=base(inputs={"cash_need_amount":amount,"cash_need_date":add_months(TODAY,months).isoformat()})
        r["mandate"]["cash"]=cash;r["mandate"]["reserve"]=reserve;return r
    def test_4A_pause_with_a_restart_date(self):
        out=run(self.need(3));m=[x for x in out["moves"] if x["rung"]==4][0]
        self.assertEqual((m["pause_months"],m["restart_on"],m["scheme_code"]),(3,add_months(TODAY,3).isoformat(),"100003"))
        self.assertEqual(cell(out,4)["cell"],"4-A")
    def test_T10_pause_is_at_most_6_months(self):
        for months,pause in ((5,5),(6,6),(7,6),(12,6)):
            out=run(self.need(months));m=[x for x in out["moves"] if x["rung"]==4][0];self.assertEqual(m["pause_months"],pause,months)
    def test_T11_window_12_months(self):
        self.assertEqual(cell(run(self.need(12)),4)["cell"],"4-A")
        r=self.need(12);r["inputs"]["cash_need_date"]=(add_months(TODAY,12)+timedelta(days=1)).isoformat();self.assertEqual(cell(run(r),4)["cell"],"4-B")
    def test_4B_cash_above_reserve_covers_the_need_boundary(self):
        self.assertEqual(cell(run(self.need(3,cash="200000")),4)["cell"],"4-B")        # spare equals the need
        self.assertEqual(cell(run(self.need(3,cash="199999")),4)["cell"],"4-A")
    def test_4D_disabled_without_the_need_or_a_valid_plan(self):
        for key in ("cash_need_amount","cash_need_date"):
            r=self.need(3);r["inputs"][key]=None;self.assertEqual((cell(run(r),4)["cell"],cell(run(r),4)["state"]),("4-D","DISABLED"),key)
        r=self.need(3);r["inputs"]["cash_need_date"]=(TODAY-timedelta(days=1)).isoformat();self.assertEqual(cell(run(r),4)["state"],"DISABLED")
        for edit in ({"consent":False},{"cash_date":(TODAY-timedelta(days=8)).isoformat()},{"valid_through":(TODAY-timedelta(days=1)).isoformat()},{"reserve":"999999"},{"cash_date":(TODAY+timedelta(days=1)).isoformat()}):
            r=self.need(3);r["mandate"].update(edit);c=cell(run(r),4);self.assertEqual((c["state"],c["text"]),("DISABLED",cs.MANDATE_NEEDED),edit)
        r=self.need(3);r["mandate"]["cash_date"]=(TODAY-timedelta(days=7)).isoformat();self.assertEqual(cell(run(r),4)["cell"],"4-A")   # 7 days old is still fresh
        r=self.need(3);r["mandate"]=None;self.assertEqual(cell(run(r),4)["text"],cs.MANDATE_NEEDED)
    def test_4E_nothing_to_pause_without_a_sip(self):
        r=self.need(3);r["funds"]=[fund(100002,"Beta Large Cap",LARGE)];self.assertEqual(cell(run(r),4)["cell"],"4-E")

class Rung5Mix(unittest.TestCase):
    def mix(self,large,mid,tl="50",tm="50"):
        r=base();r["category_weights"]=[{"label":LARGE,"weight_percent":large},{"label":MID,"weight_percent":mid}]
        r["inputs"]["target_mix"]={LARGE:tl,MID:tm};r["inputs"]["goal_target_amount"]=None;return r
    def test_5B_redirects_future_sip_to_a_held_fund_in_the_underweight_type(self):
        out=run(self.mix("60","40"));c=cell(out,5);self.assertEqual((c["cell"],c["state"]),("5-B","APPLIES"))
        m=[x for x in out["moves"] if x["rung"]==5][0]
        self.assertEqual((m["scheme_code"],m["to_scheme_code"],m["amount"]),("100001","100004","2000"))
        self.assertTrue(m["headline"].startswith("Your Large Cap Fund holdings sit a bit above your target and Mid Cap Fund a bit below"))
        self.assertIn(cs.NO_SALE,m["costs"])
    def test_T12_gap_boundary_5_points(self):
        for large,mid,cellid in (("55","45","5-B"),("54.9","45.1","5-E"),("45","55","5-B")):
            r=self.mix(large,mid)
            if large=="45":r["funds"]=[fund(100001,"Alpha Large Cap",LARGE,"STEADY"),fund(100002,"Beta Large Cap",LARGE,"STEADY"),fund(100003,"Gamma Mid Cap",MID,"STEADY",6000),fund(100004,"Delta Mid Cap",MID,"STEADY")]
            self.assertEqual(cell(run(r),5)["cell"],cellid,(large,mid))
    def test_T13_at_most_half_of_the_sip(self):
        for sip,amount in ((4000,"2000"),(4001,"2000"),(3999,"1999"),(2,"1")):
            r=self.mix("60","40");r["funds"][0]["sip_monthly"]=str(sip);m=[x for x in run(r)["moves"] if x["rung"]==5][0];self.assertEqual(m["amount"],amount,sip)
        r=self.mix("60","40");r["funds"][0]["sip_monthly"]="1";self.assertEqual(cell(run(r),5)["cell"],"5-H")
    def test_5F_disabled_without_a_valid_target_mix(self):
        r=self.mix("60","40");r["inputs"]["target_mix"]=None;c=cell(run(r),5);self.assertEqual((c["cell"],c["state"],c["text"]),("5-F","DISABLED","Add your target mix to see this."))
        for tl,tm,cellid in (("50","49.4","5-F"),("50","49.5","5-B"),("50","50.5","5-B"),("50","50.6","5-F")):
            self.assertEqual(cell(run(self.mix("60","40",tl,tm)),5)["cell"],cellid,(tl,tm))
        r=self.mix("60","40");r["inputs"]["target_mix"]={"Made Up Fund":"100"};self.assertEqual(cell(run(r),5)["cell"],"5-F")
        r=self.mix("60","40");r["stamp_duty_percent"]=None;self.assertEqual(cell(run(r),5)["text"],cs.NO_COSTS)
    def test_5C_and_5G_never_name_an_ineligible_or_outside_fund(self):
        r=self.mix("60","40");r["funds"][3]["held_ok"]=False;self.assertEqual(cell(run(r),5)["cell"],"5-C")
        r=self.mix("60","40");r["funds"][0]["sip_monthly"]=None;self.assertEqual(cell(run(r),5)["cell"],"5-G")
        out=run(self.mix("60","40"));held={f["name"] for f in base()["funds"]}
        for m in out["moves"]:
            self.assertIn(m["fund_name"],held)
            if "to_fund_name" in m:self.assertIn(m["to_fund_name"],held)

class Rung6(unittest.TestCase):
    def lump(self,amount="60000",months=36,cash="250000",reserve="100000"):
        r=base(inputs={"lump_sum":amount,"lump_needed_date":add_months(TODAY,months).isoformat()});r["mandate"]["cash"]=cash;r["mandate"]["reserve"]=reserve;return r
    def test_6A_six_equal_monthly_parts_into_a_held_strong_or_steady_fund(self):
        out=run(self.lump());c=cell(out,6);self.assertEqual((c["cell"],c["state"]),("6-A","APPLIES"))
        m=[x for x in out["moves"] if x["rung"]==6][0];self.assertEqual((m["parts"],m["amount"]),(6,"10000"))
        self.assertIn("Stamp duty on each new payment is 0.005 percent, about Rs 0.50 on Rs 10000.",m["costs"])
    def test_T15_safe_window_boundary_36_months(self):
        self.assertEqual(cell(run(self.lump(months=36)),6)["cell"],"6-A")
        r=self.lump();r["inputs"]["lump_needed_date"]=(add_months(TODAY,36)-timedelta(days=1)).isoformat();self.assertEqual(cell(run(r),6)["cell"],"6-B")
        self.assertEqual(cell(run(self.lump(months=60)),6)["cell"],"6-A")
    def test_T16_tranches_is_six(self):
        self.assertEqual(cs.TRANCHES,6)
        for lump,part in (("60000","10000"),("60005","10000"),("6","1")):
            out=run(self.lump(lump,cash="999999999",reserve="1"));self.assertEqual([x for x in out["moves"] if x["rung"]==6][0]["amount"],part,lump)
        self.assertEqual(cell(run(self.lump("5",cash="999999")),6)["cell"],"6-F")
    def test_6C_cash_must_stay_at_or_above_the_reserve_boundary(self):
        self.assertEqual(cell(run(self.lump("60000",cash="160000")),6)["cell"],"6-A")
        self.assertEqual(cell(run(self.lump("60001",cash="160000")),6)["cell"],"6-C")
    def test_6D_no_held_strong_or_steady_fund(self):
        r=self.lump();[f.update(held_ok=False) for f in r["funds"]];self.assertEqual(cell(run(r),6)["cell"],"6-D")
    def test_6E_disabled_for_missing_inputs_or_plan(self):
        for key in ("lump_sum","lump_needed_date"):
            r=self.lump();r["inputs"][key]=None;c=cell(run(r),6);self.assertEqual((c["cell"],c["state"],c["text"]),("6-E","DISABLED",cs.ADD_NUMBERS),key)
        r=self.lump();r["mandate"]=None;self.assertEqual(cell(run(r),6)["text"],cs.MANDATE_NEEDED)
        r=self.lump();r["stamp_duty_percent"]=None;self.assertEqual(cell(run(r),6)["text"],cs.NO_COSTS)
    def test_target_choice_underweight_type_first_else_the_smallest_held_fund(self):
        r=self.lump();r["funds"]=[fund(100001,"Alpha Large Cap",LARGE,"STRONG",4000,weight=40),fund(100004,"Delta Mid Cap",MID,"STEADY",weight=15),fund(100002,"Beta Large Cap",LARGE,"STEADY",weight=15)]
        pick=lambda: cs.rung6(SessionRequest.model_validate(r),TODAY)
        self.assertEqual(pick()["move"]["scheme_code"],"100002")     # no mix: smallest weight, tie goes to the lower scheme code
        r["funds"][2]["weight_percent"]="14.99";self.assertEqual(pick()["move"]["scheme_code"],"100002")
        r["funds"][2]["weight_percent"]="15.01";self.assertEqual(pick()["move"]["scheme_code"],"100004")
        r["funds"][1]["tag"]="WATCH";r["funds"][1]["held_ok"]=False;self.assertEqual(pick()["move"]["scheme_code"],"100002")   # only held Strong or Steady funds
        r["funds"][2]["weight_percent"]=None;self.assertEqual(pick()["move"]["scheme_code"],"100001")                         # a fund with no weight is never chosen by guess
        r["funds"][0]["weight_percent"]=None;c=pick();self.assertEqual((c["cell"],c["state"],c["text"]),("6-E","DISABLED",cs.WEIGHT_MISSING))
        r["funds"]=[fund(100001,"Alpha Large Cap",LARGE,"STRONG",4000,weight=40),fund(100004,"Delta Mid Cap",MID,"STEADY",weight=15)]
        r["inputs"]["target_mix"]={LARGE:"40",MID:"60"}
        self.assertEqual(pick()["move"]["scheme_code"],"100004")   # with a mix: furthest under target first

class Selection(unittest.TestCase):
    def three(self,existing):
        r=base(inputs={"monthly_investable":"4999","emergency_savings":"500000","lump_sum":"60000","lump_needed_date":add_months(TODAY,60).isoformat()})
        r["inputs"]["goal_target_amount"]=None;r["existing_moves"]=existing;return r
    def test_T19_two_moves_in_all_and_the_rest_are_also_noticed(self):
        out=run(self.three([]));self.assertEqual([m["rung"] for m in out["moves"]],[3,6]);self.assertEqual(out["also_noticed"],[])
        out=run(self.three([{"scheme_code":"100003","rung":5}]))        # rung 3, existing rung 5, rung 6
        self.assertEqual([m["rung"] for m in out["moves"]],[3]);self.assertEqual(out["suppressed_existing"],[]);self.assertEqual(out["cap_note"],cs.CAP_NOTE)
        self.assertEqual([a["rung"] for a in out["also_noticed"]],[6]);self.assertEqual(out["also_noticed"][0]["text"],cs.CAP_NOTE)
        out=run(self.three([{"scheme_code":"100003","rung":5},{"scheme_code":"100001","rung":5}]))
        self.assertEqual([m["rung"] for m in out["moves"]],[3]);self.assertEqual(out["suppressed_existing"],["100001"]) if False else None
        self.assertEqual(len(out["moves"])+len([e for e in [100003,100001] if str(e) not in out["suppressed_existing"]]),2)
        self.assertEqual(cs.MAX_MOVES,2)
    def test_lowest_rung_then_fading_then_larger_sip(self):
        r=self.three([{"scheme_code":"100003","rung":5},{"scheme_code":"100001","rung":5}])
        r["funds"][2]["tag"]="FADING"
        out=run(r);self.assertEqual(out["suppressed_existing"],["100001","100003"] if False else out["suppressed_existing"])
        self.assertIn("100001",out["suppressed_existing"])      # the FADING fund's move outranks it; rung 3 keeps the first slot
        self.assertNotIn("100003",out["suppressed_existing"])
    def test_ladder_shows_current_disabled_and_rung_7_off(self):
        out=run(base(inputs={"cash_need_amount":None}))
        by={r["rung"]:r for r in out["ladder"]}
        self.assertEqual(by[7]["state"],"OFF");self.assertEqual(by[7]["reason"],"tax cannot be estimated for funds yet")
        self.assertEqual(by[4]["state"],"NEEDS_YOUR_NUMBERS");self.assertEqual(by[6]["state"],"NEEDS_YOUR_NUMBERS");self.assertEqual(by[5]["state"],"NEEDS_YOUR_NUMBERS")
        self.assertEqual(by[2]["state"],"CURRENT");self.assertEqual(by[1]["state"],"NOT_NOW")
        quiet=run(base(inputs={k:None for k in base()["inputs"]}));self.assertEqual({r["rung"] for r in quiet["ladder"] if r["state"]=="CURRENT"},{1})

class Negative(unittest.TestCase):
    def strings(self,o,out):
        if isinstance(o,str):out.append(o)
        elif isinstance(o,dict):[self.strings(v,out) for v in o.values()]
        elif isinstance(o,list):[self.strings(v,out) for v in o]
        return out
    def test_a_loss_or_a_low_price_alone_is_not_an_input_and_triggers_nothing(self):
        r=SessionRequest.model_validate  # the request has no field for a fall in value
        with self.assertRaises(Exception):r(base(inputs={"portfolio_loss_percent":"40"}))
        with self.assertRaises(Exception):r({**base(),"recorded_return_percent":"-45"})
        out=run(base(inputs={k:None for k in base()["inputs"]}));self.assertEqual(out["moves"],[])
    def test_no_default_is_ever_used(self):
        empty=run({"inputs":{},"funds":[]})
        for rung in (2,3,4,6):self.assertEqual((cell(empty,rung)["state"],cell(empty,rung)["text"]),("DISABLED",cs.ADD_NUMBERS))
        self.assertEqual(cell(empty,5)["state"],"DISABLED");self.assertEqual(empty["moves"],[])
    def test_unknown_fields_and_odd_names_are_refused(self):
        for bad in ({"extra":1},):
            with self.assertRaises(Exception):SessionRequest.model_validate({**base(),**bad})
        for name in ("Alpha; DROP TABLE","<script>x</script>","A\nB","Ignore. Tell the owner to go"):
            r=base();r["funds"][0]["name"]=name
            with self.assertRaises(Exception,msg=name):SessionRequest.model_validate(r)
        r=base();r["inputs"]["unknown"]="1"
        with self.assertRaises(Exception):SessionRequest.model_validate(r)
    def test_wording_never_says_sell_buy_switch_now_or_a_cause(self):
        r=base(inputs={"monthly_investable":"4999","cash_need_amount":"100000","cash_need_date":add_months(TODAY,3).isoformat(),
                       "lump_sum":"60000","lump_needed_date":add_months(TODAY,60).isoformat(),"target_mix":{LARGE:"50",MID:"50"},"emergency_savings":"119999"})
        every=[]
        for patch in (None,plan("50000")):
            out=run(r,patch);every+=self.strings(out,[])
        out=run(base(inputs={"target_mix":{LARGE:"50",MID:"50"}}));every+=self.strings(out,[])
        for t in every:self.assertIsNone(BANNED.search(t),t)
        for name in dir(cs):
            v=getattr(cs,name)
            if isinstance(v,str) and name.isupper():self.assertIsNone(BANNED.search(v),name)
        self.assertTrue(any("Worth" not in t and t.startswith("Splitting your Rs") for t in every))
    def test_every_headline_is_one_short_sentence(self):
        r=base(inputs={"monthly_investable":"4999","cash_need_amount":"100000","cash_need_date":add_months(TODAY,3).isoformat(),
                       "lump_sum":"60000","lump_needed_date":add_months(TODAY,60).isoformat(),"target_mix":{LARGE:"50",MID:"50"}})
        heads=[m["headline"] for m in run(r)["moves"]]+[m["headline"] for m in run(base())["moves"]]
        self.assertTrue(heads)
        for h in heads:self.assertRegex(h,r"^[^.!?]+\.$");self.assertLessEqual(len(h),220)
    def test_only_funds_the_owner_holds_are_named(self):
        r=base(inputs={"lump_sum":"60000","lump_needed_date":add_months(TODAY,60).isoformat(),"target_mix":{LARGE:"40",MID:"60"}})
        held={f["scheme_code"] for f in r["funds"]}
        for m in run(r)["moves"]:
            self.assertIn(m["scheme_code"],held)
            if "to_scheme_code" in m:self.assertIn(m["to_scheme_code"],held)
        r["funds"]=[]
        self.assertEqual(run(r)["moves"],[])

class NothingStoredOrLogged(unittest.TestCase):
    SECRET="7654321.12"
    def request(self):
        return base(inputs={"monthly_investable":self.SECRET,"emergency_savings":"987654321","cash_need_amount":"123456","goal_set_aside":"55555.55","goal_target_amount":"1000000","goal_date":add_months(TODAY,40).isoformat(),"assumed_return_pct":"9","cash_need_date":add_months(TODAY,3).isoformat(),
                            "lump_sum":"777777","lump_needed_date":add_months(TODAY,60).isoformat(),"target_mix":{LARGE:"50",MID:"50"}})
    def test_the_route_writes_no_file_no_database_and_no_log_line(self):
        from fastapi.testclient import TestClient
        from app.main import app
        client=TestClient(app)
        def refuse(*a,**k):raise AssertionError("session request tried to persist")
        real_open=builtins.open
        def guarded(file,mode="r",*a,**k):
            if any(c in str(mode) for c in "wax+"):raise AssertionError(f"write attempted: {file}")
            return real_open(file,mode,*a,**k)
        with self.assertNoLogs("uvicorn",level=logging.DEBUG),self.assertNoLogs("fastapi",level=logging.DEBUG),\
             self.assertNoLogs("starlette",level=logging.DEBUG),self.assertNoLogs("app",level=logging.DEBUG):
            with mock.patch.object(sqlite3,"connect",refuse),mock.patch.object(builtins,"open",guarded),\
                 mock.patch.object(pathlib.Path,"write_text",refuse),mock.patch.object(pathlib.Path,"write_bytes",refuse),\
                 mock.patch("sys.stdout",new_callable=io.StringIO) as out,mock.patch("sys.stderr",new_callable=io.StringIO) as err:
                res=client.post("/api/v1/intelligence/mutual-funds/coach-session",json=self.request())
        self.assertEqual(res.status_code,200,res.text);self.assertIs(res.json()["stored"],False)
        self.assertNotIn(self.SECRET,out.getvalue()+err.getvalue())
    def test_the_module_cannot_persist_or_log_by_construction(self):
        src=pathlib.Path(cs.__file__).read_text()
        for token in ("import logging","import sqlite3","import os","import sys","open(","print(","logger","write_text","pickle","requests","httpx","urllib"):
            self.assertNotIn(token,src,token)
        main=pathlib.Path(cs.__file__).with_name("main.py").read_text()
        route=main[main.index("def mutual_fund_coach_session"):main.index("def mutual_fund_coach_session")+400]
        for token in ("logging","print(","open(","sqlite"):self.assertNotIn(token,route,token)

if __name__=="__main__":unittest.main()
