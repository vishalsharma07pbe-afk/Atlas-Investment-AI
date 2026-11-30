#!/usr/bin/env python3
"""Actual FinanceMode component against the isolated local preview; synthetic only."""
from playwright.sync_api import sync_playwright, expect
HOST = "http://127.0.0.1:5173"
PRIVATE = "http://127.0.0.1:5181"
URL = HOST + "/scripts/finance-overlay-fixture.html"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(viewport={"width":1440,"height":900},reduced_motion="reduce")
    page = context.new_page()
    unexpected = []
    errors = []
    def route(r):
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
        page.goto(URL,wait_until="domcontentloaded")
        page.get_by_role("button",name="Research counter 0").click()
        page.evaluate("window.scrollTo(0,180)")
        before = page.evaluate("scrollY")
        launch=page.get_by_role("button",name="Open financial agent")
        launch.click()
        dialog=page.get_by_role("dialog",name="Financial agent")
        expect(dialog).to_be_visible()
        expect(page.locator("iframe[title='Private financial workspace']")).to_be_visible(timeout=15000)
        private=page.frame_locator("iframe[title='Private financial workspace']")
        expect(private.get_by_role("button",name="Explore empty workspace")).to_be_visible()
        assert page.evaluate("document.querySelector('iframe').contentDocument===null")
        assert page.evaluate("document.querySelector('dialog').getBoundingClientRect().width < innerWidth")
        assert page.evaluate("getComputedStyle(document.querySelector('dialog'),'::backdrop').backdropFilter") != "none"
        private.get_by_role("button",name="Explore empty workspace").click()
        expect(private.get_by_role("heading",name="Personal Financial & Wealth Intelligence",exact=True)).to_be_visible()
        expect(private.get_by_role("heading",name="How can I help you with your money?")).to_be_visible()
        private.get_by_role("button",name="Review finances",exact=True).click()
        expect(private.get_by_role("heading",name="Financial health review")).to_be_visible()
        private.get_by_role("button",name="New conversation").click()
        private.get_by_label("Ask about your finances").fill("Can I afford a 12 lakh car?")
        private.get_by_role("button",name="Send question").click()
        expect(private.get_by_text("Needs reconciled records",exact=True)).to_be_visible()
        private.get_by_role("button",name="Money activity",exact=True).click()
        private.get_by_label("Amount (₹)",exact=True).fill("150.25")
        private.get_by_role("button",name="Save activity").click()
        expect(private.get_by_text("Payments to review · 1",exact=True)).to_be_visible()
        page.get_by_role("button",name="Minimize financial agent").click()
        expect(dialog).not_to_be_visible()
        expect(page.get_by_role("button",name="Research counter 1")).to_be_visible()
        assert page.url == URL
        assert page.evaluate("scrollY") == before
        # Minimize is a presentation change, not a vault reload or new browser tab.
        launch.click()
        expect(private.get_by_text("Payments to review · 1",exact=True)).to_be_visible()
        private.get_by_label("Confirm category").select_option("Food")
        expect(private.get_by_text("Payments to review · 0",exact=True)).to_be_visible()
        private.get_by_role("heading",name="Money in & out",exact=True,level=1).press("Escape")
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
    finally:
        context.close()
        browser.close()
