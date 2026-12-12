#!/usr/bin/env python3
"""Actual FinanceMode component against the isolated local preview; synthetic only."""
from playwright.sync_api import sync_playwright, expect
import json
from datetime import datetime, timezone
import os
from pathlib import Path
HOST = "http://127.0.0.1:5173"
PRIVATE = "http://127.0.0.1:5181"
URL = HOST + "/scripts/finance-overlay-fixture.html"

with sync_playwright() as p:
    webkit_scroll = os.environ.get("ATLAS_WEBKIT_SCROLL") == "1"
    browser = (p.webkit if webkit_scroll else p.chromium).launch(headless=True)
    context = browser.new_context(viewport={"width":1440,"height":900},reduced_motion="reduce")
    page = context.new_page()
    unexpected = []
    errors = []
    snapshot = {"revision": 0, "envelope": None}
    def route(r):
        if "/atlas-form-probe" in r.request.url:
            unexpected.append("native form request escaped isolation")
            return r.abort()
        if r.request.url == HOST+"/api/v1/finance/snapshot":
            if r.request.method == "PUT":
                body = r.request.post_data_json
                assert set(body) == {"revision", "envelope"}
                if body["revision"] != snapshot["revision"]:
                    return r.fulfill(status=409, body="conflict")
                if body["envelope"] is not None:
                    assert set(json.loads(body["envelope"])) == {"version", "salt", "iv", "ciphertext"}
                    assert "150.25" not in body["envelope"] and "synthetic-passphrase-2026" not in body["envelope"]
                snapshot.update(revision=snapshot["revision"]+1, envelope=body["envelope"])
            return r.fulfill(json=snapshot)
        if r.request.url == HOST+"/api/v1/research-workspace/sip-plans":
            return r.fulfill(json=[{"id":"synthetic-sip","scheme_code":123,"scheme_name":"SYNTHETIC FUND","monthly_amount":2500,"next_installment_date":"2026-12-05","active":True}])
        if r.request.url == HOST+"/api/v1/portfolio/review":
            return r.fulfill(json={"generated_at":datetime.now(timezone.utc).isoformat(),"holding_count":1,"attention_count":1,"data_gap_count":1,"holdings":[{"id":1}],"opportunity_context":{"status":"UNAVAILABLE"}})
        if r.request.url.startswith((HOST+"/",PRIVATE+"/")):
            r.continue_()
        elif r.request.url == "http://127.0.0.1:5174/":
            r.fulfill(content_type="text/html",body='<iframe src="'+PRIVATE+'/private-finance.html"></iframe>')
        else:
            unexpected.append("unexpected request")
            r.abort()
    context.route("**/*",route)
    page.on("pageerror",lambda _:errors.append("runtime exception"))
    try:
        if webkit_scroll:
            page.goto(URL+"?integrated=1",wait_until="domcontentloaded")
            page.get_by_role("button",name="Open Personal AI").click()
            page.get_by_role("button",name="Create your private workspace").click()
            page.get_by_label("Passphrase",exact=True).fill("synthetic-passphrase-2026")
            page.get_by_role("button",name="Create financial records").click()
            expect(page.locator(".pf-reference-home:not(.pf-reference-locked)")).to_be_visible(timeout=20000)
            page.get_by_role("navigation",name="Financial navigation").get_by_role("button",name="Transactions",exact=True).click()
            for width,height in ((1100,650),(390,680)):
                page.set_viewport_size({"width":width,"height":height})
                page.wait_for_function("""([width,height]) => {
                    const box=document.querySelector('#atlas-personal-ai').getBoundingClientRect();
                    return innerWidth===width && innerHeight===height && box.top>=0 && box.left>=0 &&
                        box.right<=width && box.bottom<=height;
                }""",arg=[width,height])
                surface=page.locator(".atlas-finance-scroll-surface")
                expect(surface).to_be_visible()
                surface.evaluate("el=>el.scrollTop=0")
                assert surface.evaluate("el=>el.scrollHeight>el.clientHeight")
                background=page.evaluate("scrollY")
                box=surface.bounding_box()
                page.mouse.move(box["x"]+box["width"]*.75,box["y"]+box["height"]*.6)
                page.mouse.wheel(0,600)
                page.wait_for_function("document.querySelector('.atlas-finance-scroll-surface').scrollTop>0")
                assert page.evaluate("scrollY")==background
            assert not unexpected and not errors
            print("WebKit integrated native scroll and background isolation passed")
            raise SystemExit(0)
        page.goto(URL,wait_until="domcontentloaded")
        page.get_by_role("button",name="Research counter 0").click()
        page.evaluate("window.scrollTo(0,180)")
        before = page.evaluate("scrollY")
        layout_before=page.locator(".layout").bounding_box()["width"]
        launch=page.get_by_role("button",name="Open Personal AI")
        launch.click()
        dialog=page.get_by_role("dialog",name="Personal AI")
        expect(dialog).to_be_visible()
        expect(page.locator("iframe")).to_have_count(0)
        page.get_by_role("button",name="Open isolated test workspace",exact=True).click()
        expect(page.locator("iframe[title='Private financial workspace']")).to_be_visible(timeout=15000)
        private=page.frame_locator("iframe[title='Private financial workspace']")
        expect(private.get_by_role("button",name="Explore empty workspace")).to_be_visible()
        assert page.evaluate("document.querySelector('iframe').contentDocument===null")
        assert page.evaluate("document.querySelector('#atlas-personal-ai').getBoundingClientRect().width < innerWidth")
        assert page.evaluate("getComputedStyle(document.body).overflow") == "hidden"
        assert abs(page.locator(".layout").bounding_box()["width"]-layout_before)<2
        assert page.evaluate("getComputedStyle(document.querySelector('#atlas-personal-ai'),'::backdrop').backdropFilter")!="none"
        assert page.evaluate("document.querySelector('#atlas-personal-ai').matches(':modal')")
        expect(page.get_by_label("Panel width")).to_have_count(0)
        private.get_by_role("button",name="Explore empty workspace").click()
        expect(private.get_by_role("heading",name="Personal Financial & Wealth Intelligence",exact=True)).to_be_visible()
        expect(private.get_by_role("heading",name="How can I help you with your money?")).to_be_visible()
        private.get_by_role("button",name="Review finances",exact=True).click()
        expect(private.get_by_role("heading",name="Financial health review")).to_be_visible()
        private.get_by_role("button",name="New conversation").click()
        private.get_by_label("Ask about your finances").fill("Can I afford a 12 lakh car?")
        private.get_by_role("button",name="Send question").click()
        expect(private.get_by_role("heading",name="Purchase affordability · recorded cash scenario",exact=True)).to_be_visible()
        expect(private.get_by_text("Needs reconciled records",exact=True)).to_be_visible()
        # The isolated iframe must dispatch local React submit events, while its
        # existing form-action none CSP still blocks native form transmissions.
        for action, method in ((PRIVATE+"/atlas-form-probe", "GET"), (HOST+"/atlas-form-probe", "POST")):
            blocked = private.locator("body").evaluate("""(body, config) => new Promise(resolve => {
                const form = document.createElement("form");
                form.action = config.action;
                form.method = config.method;
                const value = document.createElement("input");
                value.name = "probe"; value.value = "synthetic";
                form.appendChild(value); body.appendChild(form);
                let timer;
                const finish = result => { clearTimeout(timer); document.removeEventListener("securitypolicyviolation", violation); form.remove(); resolve(result); };
                const violation = e => { if (e.effectiveDirective === "form-action") finish(true); };
                document.addEventListener("securitypolicyviolation", violation);
                timer = setTimeout(() => finish(false), 3000);
                form.submit();
            })""", {"action": action, "method": method})
            assert blocked, "Native form navigation must be blocked by CSP"
        assert not unexpected, "Unexpected request during form isolation probe"
        private.get_by_role("button",name="Additional records & automation",exact=True).click()
        private.get_by_role("dialog",name="Additional records & automation").get_by_role("button",name="Money activity",exact=False).first.click()
        private.get_by_label("Amount (₹)",exact=True).fill("150.25")
        private.get_by_role("button",name="Save activity").click()
        expect(private.get_by_text("Payments to review · 1",exact=True)).to_be_visible()
        page.get_by_role("button",name="Minimize Personal AI panel").click()
        expect(dialog).not_to_be_visible()
        expect(page.get_by_role("button",name="Research counter 1")).to_be_visible()
        assert page.url == URL
        assert page.evaluate("scrollY") == before
        # Minimize is a presentation change, not a vault reload or new browser tab.
        launch.click()
        expect(private.get_by_text("Payments to review · 1",exact=True)).to_be_visible()
        private.get_by_role("button",name="Confirm category: Review",exact=True).click()
        private.get_by_role("dialog",name="Confirm category",exact=True).get_by_role("button",name="Food",exact=True).click()
        expect(private.get_by_text("Payments to review · 0",exact=True)).to_be_visible()
        private.get_by_role("heading",name="Transactions & spending",exact=True,level=1).press("Escape")
        expect(dialog).not_to_be_visible()
        page.get_by_role("button",name="Change theme").click()
        launch.click()
        expect(private.locator("main")).to_have_attribute("data-theme","light")
        page.set_viewport_size({"width":390,"height":844})
        expect(dialog).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
        assert private.locator("html").evaluate("el=>el.scrollWidth<=innerWidth+2")
        assert len(context.pages)==1
        # A non-allowlisted loopback ancestor is rejected by CSP, even though the
        # same private document is available to the intended terminal.
        rogue=context.new_page()
        rogue.goto("http://127.0.0.1:5174/")
        rogue.wait_for_timeout(500)
        expect(rogue.frame_locator("iframe").get_by_role("button",name="Explore empty workspace")).to_have_count(0)
        assert not unexpected, "non-approved request"
        assert not errors, "runtime exception"
        print("Finance Mode overlay: actual embedded synthetic activity, minimize/resume, theme, responsive size and origin isolation passed")
        # Real integrated React workspace and existing encrypted ledger engine,
        # with disposable mock HTTP transport. Actual backend isolation is tested
        # separately in AuthIsolationIntegrationTest.
        page.goto(URL+"?integrated=1",wait_until="domcontentloaded")
        page.set_viewport_size({"width":1440,"height":900})
        page.get_by_role("button",name="Open Personal AI").click()
        expect(page.locator(".pf-reference-locked [data-reference-hero-heading]")).to_be_visible()
        expect(page.get_by_label("Passphrase",exact=True)).to_have_count(0)
        expect(page.locator(".pf-reference-home.pf-reference-locked")).to_be_visible()
        expect(page.locator(".pf-reference-rail")).to_be_visible()
        screenshots=os.environ.get("ATLAS_REFERENCE_SCREENSHOTS")
        if screenshots: Path(screenshots).mkdir(parents=True,exist_ok=True)
        page.get_by_role("button",name="Personal AI appearance").click()
        for theme in ["Dark","Light","Lavender Cloud","Peach Serenity","Midnight Orbit","Electric Prism","Emerald Graphite","Indigo Nebula","Midnight Gold","Coral Quartz","Sunset Ember","Jade Forest","Cyber Magenta","Blue Violet Aurora"]:
            page.get_by_role("group",name="Theme").get_by_role("button",name=theme,exact=True).click()
            expect(page.get_by_role("group",name="Theme").get_by_role("button",name=theme,exact=True)).to_have_attribute("aria-pressed","true")
            assert page.locator(".pf-reference-home .atlas-assistant-mark").evaluate("el=>getComputedStyle(el).backgroundImage.length>8")
            if screenshots:
                page.get_by_role("button",name="Personal AI appearance").click()
                page.get_by_role("dialog",name="Personal AI").screenshot(path=str(Path(screenshots)/(theme.lower().replace(" ","-")+"-locked.png")),animations="disabled")
                page.get_by_role("button",name="Personal AI appearance").click()
        expect(page.locator(".dashboard")).to_have_attribute("data-palette","aurora")
        expect(page.locator("main.private-finance")).to_have_attribute("data-palette","aurora")
        page.get_by_role("button",name="Personal AI appearance").click()
        page.get_by_role("button",name="Create your private workspace").click()
        expect(page.get_by_role("heading",name="Open your financial records",exact=True)).to_be_visible()
        expect(page.locator("iframe[title='Private financial workspace']")).to_have_count(0)
        page.get_by_label("Passphrase",exact=True).fill("synthetic-passphrase-2026")
        page.get_by_role("button",name="Create financial records").click()
        expect(page.locator(".pf-reference-home:not(.pf-reference-locked) [data-reference-hero-heading]")).to_be_visible(timeout=20000)
        # Verify real scroll input, not just presence of an overflow style.
        def assert_workspace_scroll(width, height):
            page.set_viewport_size({"width":width,"height":height})
            content=page.locator(".atlas-finance-scroll-surface")
            expect(content).to_be_visible()
            content.evaluate("el => el.scrollTop=0")
            box=content.bounding_box()
            assert box and box["height"]>80, "Workspace scroll viewport collapsed"
            assert content.evaluate("el=>el.scrollHeight>el.clientHeight"), "Content must overflow the bounded viewport"
            header=page.locator(".atlas-finance-header").bounding_box()
            background=page.evaluate("scrollY")
            page.mouse.move(box["x"]+box["width"]/2,box["y"]+box["height"]/2)
            page.mouse.wheel(0,600)
            page.wait_for_function("""() => document.querySelector('.atlas-finance-scroll-surface').scrollTop > 0""")
            assert abs(page.locator(".atlas-finance-header").bounding_box()["y"]-header["y"])<2
            assert page.evaluate("scrollY")==background, "Research background moved while scrolling Personal AI"
            content.evaluate("el=>el.scrollTop=el.scrollHeight")
            page.mouse.wheel(0,900)
            page.wait_for_timeout(150)
            assert page.evaluate("scrollY")==background, "Scroll escaped the bottom boundary"
            content.evaluate("el=>el.scrollTop=0")
        assert_workspace_scroll(1100,650)
        assert_workspace_scroll(390,680)
        page.set_viewport_size({"width":1440,"height":900})
        initial=snapshot["revision"]
        assert initial>=1 and snapshot["envelope"]
        page.get_by_role("navigation",name="Financial navigation").get_by_role("button",name="Transactions",exact=True).click()
        page.get_by_role("navigation",name="Activity views").get_by_role("button",name="Add payment",exact=True).click()
        page.get_by_label("Amount (₹)",exact=True).fill("150.25")
        page.get_by_role("button",name="Save transaction",exact=True).click()
        page.get_by_role("navigation",name="Activity views").get_by_role("button",name="Transactions",exact=True).click()
        expect(page.get_by_role("heading",name="Needs your attention · 1",exact=True)).to_be_visible()
        expect(page.get_by_role("heading",name="Recent transactions",exact=True)).to_be_visible()
        # A durable revision must be observable before testing lock/reopen.
        for _ in range(100):
            if snapshot["revision"]>initial: break
            page.wait_for_timeout(100)
        assert snapshot["revision"]>initial
        page.get_by_role("button",name="Minimize Personal AI panel").click()
        page.get_by_role("button",name="Open Personal AI").click()
        expect(page.get_by_role("heading",name="Needs your attention · 1",exact=True)).to_be_visible()
        expect(page.get_by_role("button",name="Lock",exact=True)).to_be_enabled(timeout=20000)
        page.get_by_role("button",name="Lock",exact=True).click()
        page.get_by_role("button",name="Unlock your workspace").click()
        page.get_by_label("Passphrase",exact=True).fill("synthetic-passphrase-2026")
        page.get_by_role("button",name="Unlock saved financial records").click()
        expect(page.locator(".pf-reference-home:not(.pf-reference-locked) [data-reference-hero-heading]")).to_be_visible(timeout=20000)
        expect(page.get_by_role("region",name="Personal AI money overview")).to_be_visible()
        overview=page.get_by_role("region",name="Personal AI money overview")
        overview.locator("button.pf-personal-category[aria-pressed]").filter(has_text="Review").click()
        expect(overview.get_by_role("heading",name="Review payments",exact=True)).to_be_visible()
        expect(overview.get_by_text("Net category amount",exact=False)).to_contain_text("150.25")
        overview.get_by_role("button",name="Close category history").click()
        expect(page.locator(".pf-reference-home:not(.pf-reference-locked)")).to_be_visible()
        if screenshots:
            page.get_by_role("button",name="Personal AI appearance").click()
            for theme in ["Dark","Light","Lavender Cloud","Peach Serenity","Midnight Orbit","Electric Prism","Emerald Graphite","Indigo Nebula","Midnight Gold","Coral Quartz","Sunset Ember","Jade Forest","Cyber Magenta","Blue Violet Aurora"]:
                page.get_by_role("group",name="Theme").get_by_role("button",name=theme,exact=True).click()
                page.get_by_role("button",name="Personal AI appearance").click()
                page.get_by_role("dialog",name="Personal AI").screenshot(path=str(Path(screenshots)/(theme.lower().replace(" ","-")+"-unlocked.png")),animations="disabled")
                page.get_by_role("button",name="Personal AI appearance").click()
            page.get_by_role("button",name="Personal AI appearance").click()
        page.get_by_role("button",name="Review my finances",exact=True).click()
        expect(page.get_by_text("Planned monthly contribution",exact=True)).to_be_visible()
        expect(page.get_by_text("Holdings requiring attention",exact=True)).to_be_visible()
        page.get_by_role("button",name="Review my expenses",exact=True).click()
        expect(page.get_by_text("Recorded spending",exact=False).first).to_be_visible()
        assert not unexpected and not errors
        print("Integrated finance: same app, authenticated-style encrypted storage, save, minimize, unlock and ledger analysis passed")
    finally:
        context.close()
        browser.close()
