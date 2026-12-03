#!/usr/bin/env python3
"""Isolated Chromium/WebKit DOM check; no owner session or broker credential."""
import argparse
import http.client
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect

BASE = "http://127.0.0.1:5173"
SYNC = "[aria-label='Automatic holdings synchronization']"


class LocalProxy(BaseHTTPRequestHandler):
    def do_GET(self):
        connection = http.client.HTTPConnection("frontend", 5173, timeout=15)
        try:
            connection.request("GET", self.path, headers={"Host": "127.0.0.1:5173"})
            response = connection.getresponse()
            body = response.read()
            self.send_response(response.status)
            for key, value in response.getheaders():
                if key.lower() not in ("content-length", "transfer-encoding", "connection"):
                    self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except BrokenPipeError:
                pass
        finally:
            connection.close()

    def log_message(self, *_args):
        pass


def check(browser_type, capability):
    browser = browser_type.launch(headless=True)
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    context.route("**/api/v1/auth/me", lambda route: route.fulfill(json={
        "id": "00000000-0000-4000-8000-000000000001",
        "email": "synthetic-ui@example.test", "role": "USER"}))
    context.route("**/api/v1/broker/upstox/vault-capability", lambda route: route.fulfill(json={
        "credential_storage": capability, "broker_account_integration": "OPTIONAL",
        "manual_holdings": "SUPPORTED"}))
    context.route("**/api/v1/broker/upstox/holdings-sync", lambda route: route.fulfill(json={
        "enabled": False, "status": "DISABLED", "token_expires_at": None,
        "last_attempt_at": None, "last_success_at": None,
        "next_attempt_at": None, "error_code": None}))
    try:
        page.goto(BASE, wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Overview", exact=True, level=1)).to_be_visible(timeout=20000)

        def settings():
            page.locator("#atlas-workspace-nav").get_by_role("button", name="Settings", exact=True).click()
            expect(page.get_by_role("heading", name="Settings", exact=True, level=1)).to_be_visible()
            expect(page.get_by_role("region", name="Market data and optional broker integration")).to_have_count(1)
            if capability == "AVAILABLE":
                disclosure = page.get_by_text("Optional broker account integration", exact=True)
                expect(disclosure).to_be_visible()
                expect(page.get_by_label("Upstox access token")).not_to_be_visible()
                disclosure.click()

        settings()
        expected = 1 if capability == "AVAILABLE" else 0
        expect(page.locator(SYNC)).to_have_count(expected)
        page.evaluate("""() => {
          window.__atlasSyncMax = document.querySelectorAll("[aria-label='Automatic holdings synchronization']").length;
          window.__atlasSyncObserver = new MutationObserver(() => {
            window.__atlasSyncMax = Math.max(window.__atlasSyncMax,
              document.querySelectorAll("[aria-label='Automatic holdings synchronization']").length);
          });
          window.__atlasSyncObserver.observe(document.body,{subtree:true,childList:true});
        }""")
        for _ in range(8):
            page.locator("#atlas-workspace-nav").get_by_role("button", name="Overview", exact=True).click()
            settings()
        page.get_by_role("button", name="Open appearance settings").click()
        dialog = page.get_by_role("dialog", name="Appearance settings")
        for theme in ("dark", "light", "dark", "light"):
            dialog.get_by_role("group", name="Theme").get_by_role("button", name=theme, exact=False).click()
            expect(page.locator(SYNC)).to_have_count(expected)
        page.keyboard.press("Escape")
        if expected:
            for _ in range(50):
                page.get_by_role("button", name="Refresh sync status").click()
            expect(page.locator(SYNC)).to_have_count(1)
        maximum = page.evaluate("window.__atlasSyncMax")
        assert maximum <= 1, f"Transient sync DOM duplication: {maximum}"
        page.reload(wait_until="domcontentloaded")
        settings()
        expect(page.locator(SYNC)).to_have_count(expected)
        assert not errors, f"Browser exception: {errors[:2]}"
        print(f"{browser_type.name} {capability}: sync DOM {expected}, maximum {maximum}; navigation, reload, theme and 50 status updates passed")
    finally:
        context.close()
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--isolated-ui-test", action="store_true", required=True)
    parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", 5173), LocalProxy)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        with sync_playwright() as playwright:
            for engine in (playwright.chromium, playwright.webkit):
                for state in ("AVAILABLE", "UNAVAILABLE_MASTER_KEY"):
                    check(engine, state)
    finally:
        server.shutdown()
