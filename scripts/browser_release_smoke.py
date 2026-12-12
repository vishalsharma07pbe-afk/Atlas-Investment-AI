#!/usr/bin/env python3
"""Real browser smoke on a disposable development stack."""
import argparse
import uuid
from urllib.parse import urlsplit
from datetime import date, timedelta
import re
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

PAGES=("Overview","My Portfolio","Intraday","Swing Trading","Short-Term Equity",
       "Long-Term Investments","Mutual Funds","Market Intelligence","Stock Explorer","AI Research","Settings")

def run(base, engine="chromium", screenshots=Path("browser-preview")):
    email=f"browser-{uuid.uuid4().hex}@example.test"
    password="disposable-browser-password-123"
    with sync_playwright() as p:
        browser=getattr(p,engine).launch(headless=True)
        context=browser.new_context(viewport={"width":1440,"height":900},reduced_motion="reduce")
        errors=[]
        page=context.new_page()
        page.on("pageerror",lambda exc:errors.append(exc.stack or str(exc)))
        try:
            registration=context.request.post(base+"/api/v1/auth/register",data={"email":email,"password":password})
            assert registration.ok,"disposable registration failed"
            page.goto(base,wait_until="domcontentloaded")
            expect(page.get_by_role("heading",name="Welcome back")).to_be_visible(timeout=20000)
            page.get_by_label("Account email").fill(email)
            page.get_by_label("Account password").fill(password)
            page.get_by_role("button",name="Open dashboard").click()
            expect(page.get_by_role("heading",name="Overview",exact=True)).to_be_visible(timeout=20000)
            # Reopen the guide explicitly rather than racing the initial mount.
            page.get_by_role("button",name="Help",exact=True).click()
            guide=page.locator("section.onboarding")
            expect(guide).to_be_visible()
            guide.locator("button.onboarding-dismiss").click()
            expect(guide).to_have_count(0)
            assert page.evaluate("localStorage.getItem('atlas:onboarding-complete:v1')")=="true","onboarding dismissal was not persisted"
            navigation=page.locator("#atlas-workspace-nav")
            def go(title):
                menu=navigation
                mobile=page.viewport_size["width"]<=780
                page.wait_for_function("""mobile => {
                    const selector=mobile ? '.atlas-mobile-navigation' : '#atlas-workspace-nav';
                    return getComputedStyle(document.querySelector(selector)).display!=="none";
                }""",arg=mobile)
                if mobile:
                    page.locator(".atlas-mobile-navigation > button").click()
                    menu=page.get_by_role("dialog",name="Navigate ATLAS")
                button=menu.get_by_role("button",name=title,exact=True)
                expect(button).to_be_visible()
                button.click()
                expect(page.get_by_role("heading",name=title,exact=True,level=1)).to_be_visible()
            screenshots.mkdir(parents=True,exist_ok=True)
            for title in PAGES:
                go(title)
                expect(navigation.get_by_role("button",name=title,exact=True)).to_have_attribute("aria-current","page")
                page.screenshot(path=screenshots/f"{engine}-desktop-{title.lower().replace(' ','-')}.png",timeout=5000)
            page.set_viewport_size({"width":375,"height":900})
            for title in PAGES:
                go(title)
                expect(page.locator("main.content")).to_be_visible()
                assert page.locator("main.content").evaluate("(el)=>{const r=el.getBoundingClientRect();return r.left>=-1 && r.right<=innerWidth+1}"),f"workspace overflows viewport: {title}"
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),f"document overflows viewport: {title}"
                expect(page.locator("select, details, summary")).to_have_count(0)
                page.screenshot(path=screenshots/f"{engine}-mobile-{title.lower().replace(' ','-')}.png",timeout=5000)
            page.set_viewport_size({"width":1440,"height":900})
            go("Overview")
            expect(page.get_by_role("region",name="Portfolio attention summary")).to_be_visible()
            overview=page.get_by_role("group",name="Overview sections")
            expect(overview.get_by_role("button")).to_have_count(6)
            for section in ("Market snapshot","Daily intelligence","Stock opportunities","Mutual fund opportunities","Events & alerts"):
                overview.get_by_role("button",name=section,exact=True).click()
                expect(page.get_by_label(section+" content",exact=True)).to_be_visible()
                expect(page.get_by_role("region",name="Recorded portfolio charts")).to_have_count(0)
            overview.get_by_role("button",name="Portfolio",exact=True).click()
            expect(page.get_by_role("region",name="Automatic research overview")).to_be_visible()
            expect(page.get_by_role("region",name="Recorded portfolio charts")).to_be_visible()
            expect(page.get_by_text("No recorded valuations",exact=True)).to_be_visible()
            assert page.locator(".dashboard").evaluate("(el)=>getComputedStyle(el).getPropertyValue('--terminal-surface').trim().length > 0"),"terminal stylesheet not applied"
            screenshots.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=screenshots/f"{engine}-overview-desktop.png",timeout=5000)
            # Verify both saved theme variants on the actual application.
            for theme in ("dark","light"):
                page.get_by_role("button",name="Open appearance settings").click()
                panel=page.get_by_role("dialog",name="Appearance settings")
                expect(panel).to_be_visible()
                assert panel.evaluate("(el)=>{const r=el.getBoundingClientRect();return r.left>=-1 && r.right<=innerWidth+1 && r.top>=-1 && r.bottom<=innerHeight+1}"),"appearance drawer outside viewport"
                panel.get_by_role("group",name="Theme").get_by_role("button",name=re.compile(theme,re.I)).click()
                expect(page.locator(".dashboard")).to_have_attribute("data-theme",theme)
                # Dark mode removes texture; light keeps the original design.
                assert page.locator(".canvas-texture").evaluate("(el)=>getComputedStyle(el).display") == ("none" if theme=="dark" else "block"),"dark texture toggle failed"
                # Appearance is a live preview, not a page-scroll lock.
                for opacity,blur in ((0,0),(0,32),(65,20),(100,40)):
                    panel.locator("#panel-opacity").fill(str(opacity))
                    panel.locator("#panel-blur").fill(str(blur))
                    page.wait_for_function("""blur => {
                        const canvas=getComputedStyle(document.querySelector('.canvas'));
                        return canvas.getPropertyValue('--canvas-blur').trim()===blur+'px' &&
                            (canvas.filter.includes('blur('+blur+'px)') || blur===0 && canvas.filter==='none');
                    }""",arg=blur)

                    assert page.evaluate("getComputedStyle(document.documentElement).overflowY !== 'hidden' && getComputedStyle(document.body).overflowY !== 'hidden'"),"appearance must not lock page scrolling"
                    page.evaluate("window.scrollTo(0,0)")
                    page.mouse.move(500,780)
                    page.mouse.wheel(0,350)
                    # Main document may be shorter than the viewport on empty fixtures.
                    if page.evaluate("document.scrollingElement.scrollHeight > innerHeight + 20"):
                        page.wait_for_function("window.scrollY > 0")
                panel.locator("#panel-opacity").fill("72")
                panel.locator("#panel-blur").fill("20")
                page.keyboard.press("Escape")
                page.screenshot(path=screenshots/f"{engine}-overview-{theme}.png",timeout=5000)
            # Verify navigation and overlay controls on narrow and desktop layouts.
            page.route("**/api/v1/instruments/search?*",lambda route:route.fulfill(json=[{
                "instrument_key":"NSE_EQ|INE000000001","exchange_code":"NSE","trading_symbol":"UIFIXTURE",
                "display_name":"Synthetic listing","isin":"INE000000001","instrument_type":"EQ"}]))
            page.route("**/api/v1/instruments/quote?*",lambda route:route.fulfill(json={
                "ltp":105.50,"as_of":"2026-01-02T10:00:00Z","source":"CI_FIXTURE"}))
            page.route("**/api/v1/mutual-funds/search?*",lambda route:route.fulfill(json=[{
                "scheme_code":987654,"scheme_name":"Synthetic Long Name Balanced Advantage Fund - Direct Plan - Growth",
                "nav":101.25,"nav_date":"2026-01-02"}]))
            for width in (768,320,1440):
                page.set_viewport_size({"width":width,"height":900})
                go("My Portfolio")
                filters=page.get_by_role("group",name="Portfolio sections")
                filters.get_by_role("button",name="Stock coach",exact=True).click()
                expect(page.get_by_role("region",name="Stock Coach")).to_be_visible()
                expect(page.get_by_role("region",name="Recorded portfolio charts")).to_have_count(0)
                filters.get_by_role("button",name="Holdings",exact=True).click()
                expect(page.get_by_role("region",name="Stock Coach")).to_have_count(0)
                editor=page.get_by_role("button",name="Add or update an investment")
                editor.click()
                modal=page.get_by_role("dialog",name="Add or update an investment")
                expect(modal).to_be_visible()
                expect(modal.get_by_role("group",name="Asset type")).to_be_visible()
                assert modal.evaluate("(el)=>{const r=el.getBoundingClientRect();return r.left>=-1 && r.right<=innerWidth+1 && r.top>=-1 && r.bottom<=innerHeight+1}"),"holding dialog outside viewport"
                picker=modal.get_by_role("button",name="Choose stock",exact=True)
                picker.click()
                stock_search=page.get_by_role("dialog",name="Choose stock",exact=True)
                expect(stock_search.get_by_role("searchbox",name="Symbol")).to_be_focused()
                page.keyboard.press("Escape")
                expect(stock_search).to_have_count(0)
                expect(modal).to_be_visible()
                expect(picker).to_be_focused()
                picker.click()
                stock_search.get_by_role("searchbox",name="Symbol").fill("uifix")
                stock_search.get_by_role("button",name=re.compile("UIFIXTURE.*Synthetic listing")).click()
                expect(stock_search).to_have_count(0)
                expect(modal.get_by_role("spinbutton",name="Last price")).to_have_value("105.5")
                modal.get_by_role("group",name="Asset type").get_by_role("button",name="Mutual fund").click()
                modal.get_by_role("button",name="Choose mutual fund",exact=True).click()
                fund_search=page.get_by_role("dialog",name="Choose mutual fund",exact=True)
                fund_search.get_by_role("searchbox",name="Symbol").fill("Synthetic")
                fund_button=fund_search.get_by_role("button",name=re.compile("Synthetic Long Name Balanced Advantage Fund"))
                expect(fund_button).to_be_visible()
                assert fund_button.evaluate("(el)=>el.scrollWidth<=el.clientWidth+1"),"fund name overflows its result"
                if width==320:page.screenshot(path=screenshots/f"{engine}-fund-search-mobile.png",timeout=5000)
                fund_button.click()
                expect(fund_search).to_have_count(0)
                expect(modal.get_by_role("spinbutton",name="Last price")).to_have_value("101.25")
                page.keyboard.press("Escape")
                expect(modal).to_have_count(0)
                expect(editor).to_be_focused()
                filters.get_by_role("button",name="Summary",exact=True).click()
                expect(page.get_by_role("region",name="Recorded portfolio charts")).to_be_visible()
                expect(page.get_by_role("region",name="Recorded valuation history")).to_be_visible()
                assert page.locator(".terminal-portfolio-visuals").evaluate("(el)=>{const r=el.getBoundingClientRect();return r.left>=-1 && r.right<=innerWidth+1}"),f"portfolio charts overflow viewport {width}"
                if width in (320,1440):
                    page.screenshot(path=screenshots/f"{engine}-portfolio-{width}.png",timeout=5000)
                page.get_by_role("button",name="Open appearance settings").click()
                panel=page.get_by_role("dialog",name="Appearance settings")
                expect(panel).to_be_visible()
                assert panel.evaluate("(el)=>{const r=el.getBoundingClientRect();return r.left>=-1 && r.right<=innerWidth+1 && r.top>=-1 && r.bottom<=innerHeight+1}"),f"appearance drawer outside viewport {width}"
                panel.get_by_role("group",name="Theme").get_by_role("button",name=re.compile("dark",re.I)).click()
                expect(page.locator(".dashboard")).to_have_attribute("data-theme","dark")
                page.keyboard.press("Escape")
                expect(page.get_by_role("dialog",name="Appearance settings")).to_have_count(0)
            # Exercise the actual chart library in Chromium using a synthetic fixture
            # intercepted only in this disposable browser context, never in the app.
            go("Stock Explorer")
            instrument={"id":987654,"exchange":"NSE","symbol":"UIFIXTURE","series":"EQ",
                        "isin":"INE000000001","security_name":"Synthetic CI chart fixture",
                        "listing_status":"ACTIVE","source":"CI_FIXTURE","source_revision":None}
            candles=[]
            for i in range(80):
                day=(date(2026,1,1)+timedelta(days=i)).isoformat()
                close=100+i*0.6+(i%5-2)*2
                candles.append({"trade_date":day,"open":close-1,"high":close+2,"low":close-3,
                    "close":close,"volume":1000+i*15,"adjustment_status":"RAW_UNADJUSTED",
                    "source_code":"CI_FIXTURE","received_at":day+"T18:00:00Z"})
            search_pattern=re.compile(r"/api/v1/instruments\?")
            page.route(search_pattern,lambda route:route.fulfill(json=[instrument]))
            page.route("**/intelligence/api/v1/intelligence/technical/987654",lambda route:route.fulfill(json={
                "instrument":instrument,"status":"AVAILABLE","as_of":candles[-1]["trade_date"],
                "candle_count":len(candles),"candles":candles,"indicators":{},"patterns":[]}))
            page.route("**/intelligence/api/v1/intelligence/technical/987654/summary",
                       lambda route:route.fulfill(json={"research":None,"notice":"CI fixture only"}))
            page.route(re.compile(r"/providers/upstox/resolve\?instrument_id=987654"),
                       lambda route:route.fulfill(json={"subscription_ready":False,"blocker":"CI_FIXTURE"}))
            page.get_by_role("textbox",name="Instrument search").fill("UIFIXTURE")
            page.get_by_role("button",name=re.compile("NSE:UIFIXTURE")).click()
            stock_sections=page.get_by_role("group",name="Stock research sections")
            expect(stock_sections.get_by_role("button")).to_have_count(9)
            stock_sections.get_by_role("button",name="Price & technicals").click()
            chart=page.get_by_role("region",name="Stock price and volume chart")
            expect(chart.locator("canvas").first).to_be_visible(timeout=10000)
            expect(chart.get_by_text("Chart rendering is unavailable.",exact=False)).to_have_count(0)
            page.get_by_role("button",name="1M",exact=True).click()
            page.get_by_role("button",name="Line",exact=True).click()
            expect(chart.locator("canvas").first).to_be_visible()
            expect(chart.get_by_text("Chart rendering is unavailable.",exact=False)).to_have_count(0)
            page.get_by_role("button",name="Candles",exact=True).click()
            chart.scroll_into_view_if_needed()
            page.screenshot(path=screenshots/f"{engine}-stock-chart-fixture-desktop.png",timeout=5000)
            page.set_viewport_size({"width":375,"height":900})
            assert chart.evaluate("(el)=>{const r=el.getBoundingClientRect();return r.left>=-1 && r.right<=innerWidth+1}"),"stock chart overflows mobile viewport"
            chart.scroll_into_view_if_needed()
            page.screenshot(path=screenshots/f"{engine}-stock-chart-fixture-mobile.png",timeout=5000)
            page.set_viewport_size({"width":1440,"height":900})
            for section in ("Financials","Valuation","Shareholding","Sector & peers","News & announcements","Investment thesis","Risk & outlook"):
                stock_sections.get_by_role("button",name=section,exact=True).click()
                expect(page.get_by_role("region",name=section,exact=True)).to_be_visible()
                expect(chart).to_have_count(0)
            page.unroute_all(behavior="wait")
            go("My Portfolio")
            page.reload(wait_until="domcontentloaded")
            expect(page.get_by_role("heading",name="My Portfolio",exact=True,level=1)).to_be_visible(timeout=20000)
            page.get_by_role("button",name="Logout",exact=True).click()
            expect(page.get_by_role("heading",name="Welcome back")).to_be_visible(timeout=20000)
            assert not errors,"Unhandled browser errors: "+"; ".join(errors[:5])
        except Exception:
            # Only disposable CI accounts are used here. Never capture real holdings.
            screenshots.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=screenshots/f"{engine}-failure.png",full_page=True,timeout=5000)
            print("Browser failure location:",page.url)
            print("Browser errors:",errors[:5])
            raise
        context.close()
        browser.close()
    print(f"PASS: {engine} sign-in, 11 preserved pages, responsive navigation, appearance overlay, persistence, logout")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disposable-ci-stack",action="store_true",required=True)
    parser.add_argument("--engine",choices=("chromium","webkit"),default="chromium")
    parser.add_argument("--screenshots",type=Path,default=Path("browser-preview"))
    parser.add_argument("--base",default="http://127.0.0.1:5173")
    args=parser.parse_args()
    local=urlsplit(args.base)
    if local.scheme!="http" or local.hostname not in ("127.0.0.1","localhost") or local.username or local.password:
        parser.error("--base must be a local HTTP address")
    run(args.base,args.engine,args.screenshots)
