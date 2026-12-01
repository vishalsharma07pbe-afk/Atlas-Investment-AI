#!/usr/bin/env python3
"""Synthetic-only Chromium checks on the disposable isolated CI compartment.
Never open an existing vault, use credentials, or upload screenshots."""
import argparse
from time import perf_counter
from playwright.sync_api import sync_playwright, expect

BASE = "http://127.0.0.1:5181"
PAGES = ("Personal Financial & Wealth Intelligence", "Money in & out", "Payment sources",
         "Financial Doctor", "Calendar & reports", "My wealth & goals",
         "Invest smarter", "Loans & protection", "Plan my money",
         "Financial journeys", "Family finance & documents", "Financial agent",
         "Notifications", "Privacy & files")

def run():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width":1440,"height":900}, reduced_motion="reduce")
        errors, outside = [], []
        def guard(route):
            if route.request.url.startswith(BASE + "/"):
                route.continue_()
            else:
                outside.append("unexpected destination")
                route.abort()
        context.route("**/*", guard)
        page = context.new_page()
        page.on("pageerror", lambda _: errors.append("browser exception"))
        try:
            started=perf_counter()
            page.goto(BASE + "/private-finance.html", wait_until="domcontentloaded")
            page.get_by_role("button", name="Open test workspace").click()
            page.get_by_role("button", name="Start a new vault").click()
            expect(page.get_by_role("heading", name="Personal Financial & Wealth Intelligence", exact=True)).to_be_visible()
            print(f"Private preview launch to unlocked synthetic workspace: {perf_counter()-started:.3f}s (CI only)")
            def go(title):
                nav = page.get_by_role("navigation", name="Private workspaces")
                navigation = page.locator("details.pf-agent-navigation")
                if not navigation.evaluate("el=>el.open"):
                    navigation.locator("summary").click()
                toggle = nav.get_by_role("button", name="Browse workspaces")
                if toggle.is_visible():
                    toggle.click()
                nav.get_by_role("button", name=title, exact=True).click()
                expect(page.get_by_role("heading", name=title, exact=True, level=1)).to_be_visible()
            for width in (1440, 375):
                page.set_viewport_size({"width":width,"height":900})
                for theme in ("light","dark"):
                    page.get_by_label("Appearance").select_option(theme)
                    expect(page.locator("main.private-finance")).to_have_attribute("data-theme",theme)
                    for title in PAGES:
                        go(title)
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), f"private viewport overflow: {title}/{width}/{theme}"
            go("Money in & out")
            page.get_by_label("Amount (₹)", exact=True).fill("150.25")
            page.get_by_role("button", name="Save activity").click()
            expect(page.get_by_text("Payments to review · 1",exact=True)).to_be_visible()
            page.get_by_label("Confirm category").select_option("Food")
            expect(page.get_by_text("Payments to review · 0",exact=True)).to_be_visible()
            go("Personal Financial & Wealth Intelligence")
            page.locator("details.pf-agent-records > summary").click()
            expect(page.get_by_role("img",name="1 recorded observations",exact=False)).to_be_visible()
            navigation=page.locator("details.pf-agent-navigation")
            if not navigation.evaluate("el=>el.open"): navigation.locator("summary").click()
            search=page.get_by_role("searchbox",name="Find a workspace")
            search.fill("calendar reports")
            page.get_by_role("navigation",name="Private workspaces").get_by_role("button",name="Calendar & reports",exact=True).click()
            page.get_by_role("button",name="90 days",exact=True).click()
            go("Personal Financial & Wealth Intelligence")
            go("Calendar & reports")
            expect(page.get_by_role("button",name="90 days",exact=True)).to_have_attribute("aria-pressed","true")
            page.get_by_role("button",name="Hide amounts").click()
            expect(page.get_by_text("Private details hidden",exact=True)).to_be_visible()
            expect(page.get_by_role("searchbox")).to_have_count(0)
            expect(page.get_by_role("button",name="Notifications",exact=True)).to_have_count(0)
            assert page.locator("fieldset.pf-fieldset").evaluate("el=>el.hidden")
            page.get_by_role("button",name="Show amounts").click()
            navigation=page.locator("details.pf-agent-navigation")
            if not navigation.evaluate("el=>el.open"): navigation.locator("summary").click()
            expect(page.get_by_role("searchbox")).to_be_visible()
            page.emulate_media(media="print")
            assert page.locator("main.private-finance").evaluate("el=>getComputedStyle(el).display")== "none"
            page.emulate_media(media="screen")
            assert not errors, "private browser runtime exception"
            assert not outside, "private workspace attempted nonlocal request"
            print("Private desktop/mobile, theme, mask, print, local-only and synthetic activity checks passed")
        finally:
            context.close()
            browser.close()

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--disposable-ci-stack",action="store_true",required=True)
    parser.parse_args()
    run()
