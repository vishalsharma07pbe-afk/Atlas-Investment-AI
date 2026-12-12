#!/usr/bin/env python3
"""Desktop/mobile Chromium acceptance. Only the synthetic mode can take screenshots."""
import argparse
from datetime import date, datetime, timedelta, timezone
from getpass import getpass
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit
import uuid

from playwright.sync_api import sync_playwright
from held_stock_decision_acceptance import accept as accept_held_stock_decisions
from held_stock_automation_acceptance import accept as accept_held_stock_automation
from local_research_acceptance import collect

RESEARCH = "/api/v1/portfolio/held-stock-research"
DECISIONS = "/api/v1/portfolio/held-stock-decisions"
MANDATE = "/api/v1/portfolio/capital-plan"
SCOPE = "OWNER_LOCAL_HELD_EQUITY_RESEARCH"
VIEWPORTS = ((1440, 960), (390, 844))


def check(condition, code):
    if not condition:
        raise RuntimeError(code)


def new_page(browser, size):
    context = browser.new_context(viewport=dict(zip(("width", "height"), size)), reduced_motion="reduce")
    context.add_init_script("localStorage.setItem('atlas:selected-tab','9');")
    return context, context.new_page()


def login(page, base, email, password):
    page.goto(base, wait_until="domcontentloaded")
    page.get_by_label("Account email").fill(email)
    page.get_by_label("Account password").fill(password)
    page.get_by_role("button", name="Open dashboard").click()
    page.get_by_role("group", name="Portfolio sections").get_by_role("button", name="Stock coach", exact=True).click()
    page.get_by_role("region", name="Stock Coach").get_by_role("heading", name="Stock Coach").wait_for()


def open_holdings(page):
    coach = page.get_by_role("region", name="Stock Coach")
    if not coach.is_visible():
        page.get_by_role("group", name="Portfolio sections").get_by_role("button", name="Stock coach", exact=True).click()
    coach.locator(".stock-coach-holdings button").first.wait_for()
    return coach


def assert_width(page, component):
    check(component.evaluate("(element) => element.scrollWidth <= element.clientWidth + 1"), "COACH_OVERFLOW")
    check(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "PAGE_OVERFLOW")


def select_tools(coach):
    detail = coach.get_by_role("article", name="Selected stock")
    for name in ("Price roadmap", "Financials and business", "Ownership and governance", "Sector and peers",
                 "Announcements and news", "Outlook", "Reasoning and sources"):
        detail.get_by_role("button", name=name, exact=True).click()
        panel = detail.get_by_role("region", name=name, exact=True)
        check(panel.is_visible() and detail.locator(".stock-coach-tool").count() == 1, "ONE_OPTIONAL_PANEL")
    detail.get_by_role("button", name="Close", exact=True).click()
    check(detail.locator(".stock-coach-tool").count() == 0, "CLOSE_OPTIONAL_PANEL")


def calculate(page, coach, entry, adverse):
    detail = coach.get_by_role("article", name="Selected stock")
    detail.get_by_role("button", name="Averaging", exact=True).click()
    detail.get_by_label("Additional shares").fill("1")
    detail.get_by_label("Purchase price (₹)").fill(str(entry))
    detail.get_by_label("Adverse price (₹)").fill(str(adverse))
    with page.expect_response(lambda res: urlsplit(res.url).path == DECISIONS+"/averaging") as response:
        detail.get_by_role("button", name="Compare with no addition").click()
    data = response.value.json()
    check(data.get("funding_status") == "NO_CAPITAL_RESERVED", "HYPOTHETICAL_SCOPE")
    detail.get_by_text("Your scenario", exact=True).wait_for()
    check(detail.get_by_role("region", name="Averaging comparison").is_visible(), "HYPOTHETICAL_VISIBLE")


def history(coach, required=False):
    coach.get_by_role("button", name="Previous decisions", exact=True).click()
    picker = coach.get_by_role("button", name="Saved decision: Choose a revision")
    if required:
        picker.wait_for(state="visible")
    if picker.count():
        picker.click()
        modal = coach.get_by_role("dialog", name="Saved decision")
        choices = modal.get_by_role("group", name="Saved decision options").get_by_role("button")
        count = choices.count()
        check(not required or count > 0, "REVISION_LIST_UNAVAILABLE")
        if count:
            choices.first.click()
            coach.get_by_role("heading", name="Historical decision").wait_for()
        else:
            modal.get_by_role("button", name="Close report").click()
    else:
        count = 0
        check(not required, "REVISION_LIST_UNAVAILABLE")
    coach.get_by_role("button", name="Close", exact=True).click()
    return count > 0


def fixture_payloads():
    today = date(2026, 12, 11)
    now = datetime.now(timezone.utc)
    prices = (284.5, 619.25, 152.8, 94.6, 441.15, 318.65, 75.8, 192.5, 124.7)
    labels = ("Meridian Paper", "Harbor Systems", "Orchard Consumer", "Summit Components", "Linden Logistics",
              "Fieldstone Energy", "River Packaging", "Pioneer Materials", "Cobalt Services")
    marks = ("MERIDIAN", "HARBOR", "ORCHARD", "SUMMIT", "LINDEN", "FIELDSTONE", "RIVER", "PIONEER", "COBALT")
    returns = (9.2, -3.8, 2.4, -6.1, 1.9, 4.3, -2.2, .8, -1.5)
    holdings, decisions = [], []
    for i, label in enumerate(labels):
        amount = prices[i]
        average = round(amount/(1+returns[i]/100), 2)
        qty = 40 + i*6
        closes = [{"trade_date": day.isoformat(), "adjustment_status": "ADJUSTED",
                   "close": round(amount*(.90 + j*.00075 + ((j*j+7*j)%23)/500), 2)}
                  for j in range(145) if (day := today-timedelta(days=144-j)).weekday() < 5]
        closes[-1]["close"] = amount
        action = "REDUCE_EXPOSURE" if i == 1 else "HOLD_MONITOR" if i in (0, 4, 5, 7) else "INSUFFICIENT_EVIDENCE"
        dated = {"status":"FRESH", "as_of":today.isoformat()}
        domains = {
            "history":{**dated,"basis":"ADJUSTED","data":{"bars":closes}},
            "technical":{**dated,"data":{"indicators":{"atr_14":round(amount*.016, 2)},"session_count":len(closes)}},
            "annual":{"status":"PARTIAL","as_of":"2026-03","data":{"items":[
                {"metric":"REVENUE","unit":"crore","latest_value":242.7,"latest_period":"2026-03","change_percent":7.3,
                 "annual_observations":[{"period":"2024-03","value":211.4},{"period":"2025-03","value":226.2},{"period":"2026-03","value":242.7}]},
                {"metric":"NET_PROFIT","latest_period":"2026-03","latest_value":24.1}]}},
            "quarterly":{"status":"MISSING"},
            "financial_health":{"status":"PARTIAL","as_of":"2026-03","data":{"cash_flows":[{"period":"2026-03","operating":23.5}]}},
        }
        holding = {"id":100+i,"instrument_id":200+i,"isin":"FIXTURE"+str(i),"exchange":"NSE","recorded_symbol":marks[i],
                   "security_name":label,"quantity":qty,"average_cost":average,"asset_type":"EQUITY","symbol":marks[i],
                   "invested_inr":qty*average,"market_value":amount*qty,"unrealized_pl_inr":round((amount-average)*qty,2),
                   "unrealized_return_pct":returns[i],
                   "price_evidence":{**dated,"basis":"OFFICIAL_NSE_FINAL_CLOSE","data":{"amount_inr":amount}},
                   "research":{"domains":domains}}
        holdings.append(holding)
        plan = {"holding_id":holding["id"], "instrument_id":holding["instrument_id"],"isin":holding["isin"],"exchange":"NSE",
                "position":{"quantity":qty,"recorded_average_inr":average},
                "primary_action":action,"candidates":[{"action":action,"preferred":True,"status":"SUPPORTED_CONDITIONAL_REVIEW",
                     "condition":"Check how much of your portfolio this stock represents before deciding whether to reduce it."}],
                "thesis":{"state":"STABLE" if i<2 else "INSUFFICIENT_EVIDENCE",
                          "reason":"POSITIVE_ANNUAL_AND_QUARTERLY_EARNINGS" if i==0 else "COMPARABLE_GROWTH_EVIDENCE_REQUIRED"},
                "confidence":{"business_quality":"MODERATE" if i<2 else "LIMITED"},
                "checkpoint":{"next_event":"NEXT_COMPARABLE_RESULTS_OR_MATERIAL_DISCLOSURE"},
                "price_plan":{"status":"NO_SUPPORTED_ENTRY_RANGE","price_date":today.isoformat(),
                             "technical_observations":{"kind":"MONITORING_ONLY","support_inr":round(amount*.95,2),
                                                       "resistance_inr":round(amount*1.07,2)}},
                "outlook":{"status":"REVIEWED_CURRENT_PER_SHARE_SCENARIOS_REQUIRED"}}
        decisions.append(plan)
    market_value = sum(h["market_value"] for h in holdings)
    for h in holdings:
        h["equity_weight_pct"] = h["market_value"]/market_value*100
    summary = {"holding_count":len(holdings),"priced_count":len(holdings),"costed_count":len(holdings),"pnl_count":len(holdings),
               "day_change_count":len(holdings),"covered_day_change_inr":185.57,"verified_market_value_inr":market_value,
               "invested_inr":sum(h["invested_inr"] for h in holdings),"covered_unrealized_pl_inr":sum(h["unrealized_pl_inr"] for h in holdings)}
    baseline = {"whole_shares_added":0,"added_notional_inr":0,"stress_cost_buffer_inr":0,"cash_required_inr":0,
                "post_add_shares":40,"new_average_before_cost_inr":260.53,"break_even_with_cost_buffer_inr":260.53,
                "exposure_valuation_mark_inr":284.5,"projected_holding_value_inr":11380,
                "projected_holding_weight_pct":8.35,"pl_at_adverse_after_cost_buffer_inr":-2421.2,
                "incremental_downside_with_cost_buffer_inr":0}
    scenario = {"whole_shares_added":1,"added_notional_inr":250,"stress_cost_buffer_inr":2.5,"cash_required_inr":252.5,
                "post_add_shares":41,"new_average_before_cost_inr":260.27,"break_even_with_cost_buffer_inr":260.33,
                "exposure_valuation_mark_inr":284.5,"projected_holding_value_inr":11664.5,
                "projected_holding_weight_pct":8.54,"pl_at_adverse_after_cost_buffer_inr":-2473.7,
                "incremental_downside_with_cost_buffer_inr":52.5}
    return {
        "/api/v1/auth/me":{"id":"synthetic-owner","email":"sample@example.test","role":"USER"},
        "/api/v1/portfolio/holdings":holdings,
        "/api/v1/portfolio/analysis":{},
        RESEARCH:{"scope":"OWNER_LOCAL_HELD_EQUITY_ONLY","summary":summary,"holdings":holdings,"coverage":{}},
        DECISIONS:{"scope":SCOPE,"status":"CURRENT","methodology":"HELD-STOCK-DECISION-2",
                   "expires_at":(now+timedelta(hours=1)).isoformat(),"holdings":decisions,
                   "previous_revisions":[{"revision":24,"generated_at":"2026-12-10T12:00:00Z"}],
                   "portfolio":{"cash_status":"OWNER_MANDATE_REQUIRED"}},
        DECISIONS+"/24":{"scope":SCOPE,"status":"HISTORICAL_RESEARCH_ONLY","revision":24,"plan":{"holdings":decisions}},
        DECISIONS+"/averaging":{"scope":SCOPE,"methodology":"HELD-STOCK-DECISION-2","status":"OWNER_DEFINED_HYPOTHETICAL",
                                "funding_status":"NO_CAPITAL_RESERVED","no_addition_baseline":baseline,"scenario":scenario},
        MANDATE:{"active":False,"revision":0,"availability":"MANDATE_REQUIRED","plan":{"status":"MANDATE_REQUIRED","allocations":[]}},
    }


def screenshots(browser, base, output):
    fixture = fixture_payloads()
    output.mkdir(parents=True, exist_ok=True)
    for size in VIEWPORTS:
        context, page = new_page(browser, size)
        try:
            page.route("**/*", lambda route: fixture_route(route, base, fixture))
            page.goto(base, wait_until="domcontentloaded")
            coach = open_holdings(page)
            assert_width(page, coach)
            check(coach.get_by_label("Equity portfolio totals").is_visible(), "PORTFOLIO_TOTALS")
            for selector, channel in ((".stock-coach-metrics .positive", 1), (".stock-coach-holdings .negative", 0)):
                check(coach.locator(selector).first.evaluate(r"""(element, channel) => {
                    const rgb = getComputedStyle(element).color.match(/\d+/g).slice(0, 3).map(Number);
                    return rgb.every((value, index) => index === channel || value < rgb[channel]);
                }""", channel), "FINANCIAL_SIGN_COLOR")
            page.add_style_tag(content=".atlas-finance-launch,.skip-link{visibility:hidden!important}")
            if size == VIEWPORTS[0]:
                coach.screenshot(path=output/"portfolio-desktop.png", animations="disabled")
            coach.locator(".stock-coach-holdings button").filter(has_text="Meridian Paper").click()
            detail = coach.get_by_role("article", name="Selected stock")
            assert_width(page, coach)
            if size == VIEWPORTS[1]:
                check(not coach.get_by_role("complementary", name="Equity holdings").is_visible(), "MOBILE_SELECTED_VIEW")
            slider = detail.get_by_label("Inspect a trading day")
            recent = slider.get_attribute("aria-valuetext")
            slider.press("Home")
            check(slider.get_attribute("aria-valuetext") != recent, "CHART_KEYBOARD_OBSERVATION")
            slider.press("End")
            page.mouse.move(1,1)
            frame = coach.locator(".stock-coach-workspace") if size == VIEWPORTS[0] else detail
            frame.screenshot(path=output/("holding-desktop.png" if size == VIEWPORTS[0] else "holding-mobile.png"), animations="disabled")
            select_tools(coach)
            calculate(page, coach, 250, 200)
            assert_width(page, coach)
            if size == VIEWPORTS[0]:
                detail.get_by_role("region", name="Averaging", exact=True).screenshot(path=output/"averaging-desktop.png", animations="disabled")
            history(coach, required=True)
            detail.get_by_role("button", name="Back to holdings").click()
            check(coach.get_by_label("Search stock holdings").is_visible(), "RETURN_TO_HOLDINGS")
        finally:
            context.close()


def fixture_route(route, base, fixture):
    target, local = urlsplit(route.request.url), urlsplit(base)
    if target.netloc != local.netloc:
        return route.abort()
    if target.path in fixture:
        return route.fulfill(json=fixture[target.path])
    if target.path.startswith(("/api/", "/intelligence/")):
        return route.fulfill(status=404, json={})
    return route.continue_()


def verify_owner(browser, base):
    print("Local ATLAS account email: ", end="", file=sys.stderr, flush=True)
    email, password = input().strip(), getpass("Local ATLAS password: ")
    context, page = new_page(browser, VIEWPORTS[0])
    try:
        login(page, base, email, password)
        del password
        coach = open_holdings(page)
        report = context.request.get(base+RESEARCH).json()
        data = context.request.get(base+DECISIONS).json()
        ids = {h["id"] for h in report["holdings"]}
        check(len(ids) == 9 and report["scope"] == "OWNER_LOCAL_HELD_EQUITY_ONLY", "NINE_ACTUAL_EQUITIES")
        check(data.get("scope") == SCOPE and data.get("status") == "CURRENT", "CURRENT_OWNER_DECISIONS")
        buttons = coach.locator(".stock-coach-holdings button")
        check(buttons.count() == len(ids), "ALL_STOCKS_VISIBLE")
        stats = {"actual_holdings":len(ids),"desktop_selected":0,"mobile_selected":0,"rendered_charts":0}
        for index in range(buttons.count()):
            button = buttons.nth(index)
            expected_title = button.locator(".stock-coach-holding-title strong").inner_text()
            button.click()
            detail = coach.get_by_role("article", name="Selected stock")
            check(detail.locator("h3").first.inner_text()==expected_title,"SELECTED_HOLDING_MATCH")
            check(detail.get_by_role("region", name="Next best move").is_visible(), "NEXT_MOVE_VISIBLE")
            check(detail.get_by_label("Your stock position").is_visible(), "POSITION_VISIBLE")
            chart = detail.get_by_role("img", name="Observed daily stock closing prices")
            stats["rendered_charts"] += int(chart.count() > 0)
            if chart.count():
                slider = detail.get_by_label("Inspect a trading day")
                check(slider.is_visible(), "CHART_KEYBOARD")
            stats["desktop_selected"] += 1
        detail = coach.get_by_role("article", name="Selected stock")
        left = coach.get_by_role("complementary", name="Equity holdings").bounding_box()
        right = detail.bounding_box()
        check(left and right and left["x"]+left["width"] <= right["x"], "DESKTOP_SPLIT_PANE")
        assert_width(page, coach)
        select_tools(coach)
        matching = next((h for h in report["holdings"] if h.get("average_cost") and
                         (h.get("price_evidence") or {}).get("status")=="FRESH"), None)
        check(matching is not None, "AVERAGING_INPUTS")
        search = coach.get_by_label("Search stock holdings")
        search.fill(matching["recorded_symbol"])
        buttons.first.click()
        calculate(page, coach, round(float(matching["price_evidence"]["data"]["amount_inr"])*.95, 4),
                  round(float(matching["price_evidence"]["data"]["amount_inr"])*.8, 4))
        stats["authenticated_averaging"] = True
        stats["authenticated_history"] = history(coach, required=True)
        page.set_viewport_size(dict(zip(("width","height"),VIEWPORTS[1])))
        for index in range(len(ids)):
            coach.get_by_role("button", name="Back to holdings").click()
            if index == 0:
                search.fill("")
            buttons.nth(index).click()
            check(not coach.get_by_role("complementary", name="Equity holdings").is_visible(), "MOBILE_SELECTED_VIEW")
            check(coach.get_by_role("region", name="Next best move").is_visible(), "MOBILE_ACTION")
            assert_width(page, coach)
            stats["mobile_selected"] += 1
        coach.get_by_role("button", name="Back to holdings").click()
        coach.get_by_text("Cash and risk limits", exact=True).click()
        check(coach.get_by_role("button", name="Configure capital mandate").is_visible() or
              coach.get_by_role("button", name="Open capital mandate").is_visible(), "CAPITAL_MANDATE_ACCESS")
        stats["capital_mandate_access"] = True
        def request(path, method="GET", body=None):
            options = {"data": body} if body is not None else {}
            response = context.request.fetch(base+path, method=method, **options)
            if not response.ok:
                raise RuntimeError("OWNER_API_UNAVAILABLE")
            return response.json()
        accepted = accept_held_stock_decisions(request)
        check(accepted["runtime"] == "PASS", "HELD_STOCK_DECISION_ACCEPTANCE")
        stats["held_stock_contract_checks"] = accepted["checks"]
        stats["decision_coverage"] = accepted["supported_component_counts"]
        automation = accept_held_stock_automation(request)
        check(automation["runtime"] == "PASS", "HELD_STOCK_AUTOMATION_ACCEPTANCE")
        stats["automation"] = {k: automation[k] for k in ("automation_health","events_by_state","events_by_severity",
                               "briefings","matured_outcomes","outcome_verdict")}
        stats["notification_panel"] = notification_panel(page)
        try:
            broad = collect(request, include_qualification_audit=True, include_advanced_audit=True,
                include_recovery_audit=True, include_result_acceptance=True, include_analyst_audit=True,
                include_multi_strategy_audit=True, include_advanced_engine_audit=True,
                include_final_engine_audit=True, include_source_audit=True)
            stats["full_research_acceptance"] = {"runtime":broad.get("runtime"),"stored_evidence":broad.get("stored_provider_evidence"),
                "source_audit":broad.get("source_audit",{}).get("status"),
                "advanced_evidence":broad.get("advanced_engine_acceptance",{}).get("status"),
                "final_evidence":broad.get("final_engine_audit",{}).get("evidence_status")}
        except (RuntimeError,ValueError,KeyError,TypeError,AttributeError):
            stats["full_research_acceptance"] = {"runtime":"BLOCKED","reason":"FULL_RESEARCH_REQUEST_UNAVAILABLE"}
        return stats
    finally:
        try:
            context.request.post(base+"/api/v1/auth/logout")
        finally:
            context.close()


def exercise_panel(page, size, touch):
    """Open and close the existing notification panel by mouse, touch and keyboard. No forced clicks: the close button must be
    the element actually under its own centre, so a sticky bar or backdrop covering it fails here."""
    page.set_viewport_size(dict(zip(("width", "height"), size)))
    panel = page.get_by_role("dialog", name="Notification center")
    def open_panel():
        page.locator(".atlas-bell").click()
        panel.get_by_role("group", name="Held-stock notifications").wait_for()
        box = panel.bounding_box()
        check(box and box["x"] >= -1 and box["x"] + box["width"] <= size[0] + 1, "NOTIFICATION_PANEL_WIDTH")
        close = panel.get_by_role("button", name="Close notifications")
        close.wait_for()
        reachable = close.evaluate("""el => {const r = el.getBoundingClientRect();
            const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
            return r.width > 0 && r.height > 0 && r.top >= 0 && r.bottom <= innerHeight && !!top && (top === el || el.contains(top));}""")
        check(reachable, "NOTIFICATION_CLOSE_COVERED")
        return close
    open_panel().click()
    panel.wait_for(state="hidden")
    close = open_panel()
    page.touchscreen.tap(*[close.bounding_box()[k] + close.bounding_box()[d] / 2 for k, d in (("x", "width"), ("y", "height"))]) if touch else close.click()
    panel.wait_for(state="hidden")
    open_panel()
    page.keyboard.press("Escape")
    panel.wait_for(state="hidden")
    check(page.locator(".atlas-bell").evaluate("el => el === document.activeElement"), "NOTIFICATION_FOCUS_RETURNED")
    close = open_panel()
    check(close.evaluate("el => el === document.activeElement"), "NOTIFICATION_CLOSE_FOCUSED")
    page.keyboard.press("Enter")
    panel.wait_for(state="hidden")
    return {"mouse": True, "touch": touch, "keyboard": True}


def notification_panel(page):
    return {name: exercise_panel(page, size, False) for name, size in (("desktop", VIEWPORTS[0]), ("mobile", VIEWPORTS[1]))}


def notification_fixture():
    fixture = fixture_payloads()
    rows = [{"id": "n%d" % i, "title": "Daily portfolio briefing %d" % i, "event_type": "PORTFOLIO_RISK",
             "message": "One development on a held stock. " * 4 + "Research only, not a trade instruction.",
             "occurred_at": "2026-12-12T12:30:00Z", "read_at": None, "source_code": "ATLAS_HELD_STOCK_AUTOMATION",
             "details": {"event_ids": [i + 1], "symbols": ["PAPER"]}} for i in range(8)]
    fixture["/api/v1/research-workspace/notifications"] = rows
    fixture["/api/v1/research-workspace/notifications/summary"] = {"unread_count": len(rows)}
    fixture["/api/v1/portfolio/held-stock-automation"] = {"preferences": {
        "immediate_enabled": True, "daily_briefing_enabled": True, "weekly_summary_enabled": False}}
    return fixture


def notification_regression(browser, base):
    fixture = notification_fixture()
    seen = {}
    for name, size in (("desktop", VIEWPORTS[0]), ("mobile", VIEWPORTS[1])):
        context = browser.new_context(viewport=dict(zip(("width", "height"), size)), has_touch=True, reduced_motion="reduce")
        context.add_init_script("localStorage.setItem('atlas:selected-tab','9');")
        page = context.new_page()
        try:
            page.route("**/*", lambda route: fixture_route(route, base, fixture))
            page.goto(base, wait_until="domcontentloaded")
            open_holdings(page)
            seen[name] = exercise_panel(page, size, True)
        finally:
            context.close()
    return seen


def isolation(browser, base):
    """Only run on the disposable stack, which permits synthetic registrations."""
    accounts=[]
    try:
        for i in range(2):
            context,page=new_page(browser,VIEWPORTS[0])
            accounts.append((context,page))
            email="stock-coach-"+uuid.uuid4().hex+"@example.test"
            password="stock-coach-disposable-password-123"
            check(context.request.post(base+"/api/v1/auth/register",data={"email":email,"password":password}).ok,"FIXTURE_REGISTER")
            login(page,base,email,password)
            check(context.request.post(base+"/api/v1/portfolio/holdings",data={"symbol":"COACH_FIXTURE_"+str(i),
                "assetType":"EQUITY","quantity":2,"averageCost":100,"lastPrice":110}).ok,"FIXTURE_HOLDING")
            page.reload(wait_until="domcontentloaded")
            open_holdings(page)
        a,b=accounts
        first=a[0].request.get(base+RESEARCH).json()["holdings"][0]
        for i,(_,page) in enumerate(accounts):
            coach=open_holdings(page)
            buttons=coach.locator(".stock-coach-holdings button")
            check(buttons.count()==1 and "COACH_FIXTURE_"+str(i) in buttons.first.inner_text(),"OWNER_UI_ISOLATION")
        own=b[0].request.get(base+RESEARCH).json()["holdings"][0]
        def post_scenario(holding_id):
            return b[1].evaluate("""async ({route,holdingId}) => {
                const response = await fetch(route, {method:"POST",headers:{"Content-Type":"application/json"},
                    body:JSON.stringify({holdingId,wholeShares:1,entryPriceInr:95})});
                return {status:response.status, scenario:await response.json().then(x=>Boolean(x.scenario)).catch(()=>false)};
            }""", {"route":DECISIONS+"/averaging","holdingId":holding_id})
        allowed=post_scenario(own["id"])
        blocked=post_scenario(first["id"])
        missing=post_scenario(9_000_000_000)
        check(allowed=={"status":200,"scenario":True},"OWN_CALCULATOR_ROUTE")
        # The servlet's protected error dispatch can translate not-found to
        # 401. A foreign holding must be indistinguishable from a missing one.
        check(blocked==missing and blocked["status"] in (401,403,404) and not blocked["scenario"],
              f"OWNER_CALCULATOR_ISOLATION_{blocked['status']}_{missing['status']}")
        check(b[0].request.get(base+"/api/v1/auth/me").ok,"OWNER_SESSION_STILL_VALID")
        guest=browser.new_context()
        try:
            check(all(guest.request.get(base+route).status==401 for route in (RESEARCH,DECISIONS,DECISIONS+"/1")),"ANONYMOUS_ISOLATION")
        finally:
            guest.close()
    finally:
        for context,_ in accounts:
            context.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base",default="http://127.0.0.1:5173")
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--owner",action="store_true")
    mode.add_argument("--synthetic-screenshots",type=Path)
    mode.add_argument("--disposable-ci-stack",action="store_true")
    mode.add_argument("--notification-panel",action="store_true")
    args=parser.parse_args()
    parsed=urlsplit(args.base)
    check(parsed.scheme=="http" and parsed.hostname in {"127.0.0.1","localhost"} and not parsed.username and not parsed.password,
          "LOOPBACK_ONLY")
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        try:
            if args.owner:
                print(json.dumps({"runtime":"PASS",**verify_owner(browser,args.base)},sort_keys=True))
            elif args.notification_panel:
                print(json.dumps({"runtime":"PASS","synthetic_only":True,"notification_panel":notification_regression(browser,args.base)}))
            elif args.synthetic_screenshots:
                screenshots(browser,args.base,args.synthetic_screenshots)
                print(json.dumps({"runtime":"PASS","synthetic_only":True,"viewports":len(VIEWPORTS),"screenshots":4}))
            else:
                isolation(browser,args.base)
                print(json.dumps({"runtime":"PASS","browser_owner_isolation":True,"synthetic_owners":2}))
        finally:
            browser.close()


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        # Playwright errors can contain position labels and request details.
        code=str(error) if type(error) is RuntimeError and str(error).isupper() else type(error).__name__
        print(json.dumps({"runtime":"BLOCKED","reason":code}))
        raise SystemExit(1) from None
