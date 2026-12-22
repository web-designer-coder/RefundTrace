"""Headless acceptance checks for the isolated demo. Never logs credentials."""

import itertools
import os
from time import perf_counter

from playwright.sync_api import expect, sync_playwright

from scripts.release_check import ROOT, origin, run


def main():
    passwords = dict(
        line.split()
        for line in run(
            "run", "--rm", "--no-deps", "-T", "migrate", "cat", "/app/accounts/accounts.txt"
        )
        .decode()
        .splitlines()
    )
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.getenv("BROWSER_CHANNEL") or None)
        errors = []
        violations = []

        def page():
            p = browser.new_page(viewport={"width": 1440, "height": 900}, bypass_csp=True)
            p.on("pageerror", lambda error: errors.append(str(error)[:120]))
            p.set_default_timeout(20000)
            return p

        def audit(p, label):
            p.add_script_tag(path=str(ROOT / "web/node_modules/axe-core/axe.min.js"))
            results = p.evaluate(
                """async()=> (await axe.run({runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>[v.id,v.nodes.slice(0,8).map(n=>[n.target.join(' '),n.failureSummary.slice(-145)])])"""
            )
            if results:
                print(label, results, flush=True)
                violations.extend(results)

        def login(p, role):
            p.goto(origin + "/workspace")
            p.get_by_label("Username").fill(role)
            p.get_by_label("Password").fill(passwords[role])
            p.locator(".loginCard button").last.click()
            p.locator(".queueItem").first.wait_for()
            expect(p.locator(".workBrand .brandLogoViewport")).to_be_visible()

        a = page()
        a.goto(origin)
        expect(a.locator(".brandLogoViewport").first).to_have_attribute("data-revealed", "true")
        stage = a.locator(".blueprintStage")
        stage.hover()
        expect(a.locator(".isExploded")).to_have_count(1)
        a.mouse.move(0, 0)
        expect(a.locator(".isExploded")).to_have_count(0)
        a.keyboard.press("Tab")
        stage.focus()
        expect(a.locator(".isExploded")).to_have_count(1)
        a.keyboard.press("Tab")
        audit(a, "landing")
        for width in [320, 390, 540, 760]:
            a.set_viewport_size({"width": width, "height": 844})
            a.wait_for_timeout(600)
            assert a.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
            canvas = a.locator(".blueprintCanvas").bounding_box()
            cards = [c.bounding_box() for c in a.locator(".traceCard").all()]
            print(
                "Blueprint",
                width,
                [(round(c["y"] - canvas["y"]), round(c["height"])) for c in cards],
                flush=True,
            )
            assert all(c["y"] + c["height"] <= canvas["y"] + canvas["height"] + 1 for c in cards)
            assert all(b["y"] >= a1["y"] + a1["height"] - 1 for a1, b in itertools.pairwise(cards))
        a.set_viewport_size({"width": 390, "height": 844})
        login(a, "reviewer")
        assert a.evaluate("document.documentElement.scrollWidth<=innerWidth")
        a.get_by_text("Run investigation", exact=True).click()
        a.locator(".aiResult").wait_for()
        print(a.locator(".confidence").inner_text(), flush=True)
        audit(a, "reviewer")
        a.set_viewport_size({"width": 1440, "height": 900})
        a.locator(".workBrand").click()
        expect(a).to_have_url(origin + "/")
        a.goto(origin + "/workspace")
        a.locator(".queueItem").first.wait_for()
        admin = page()
        login(admin, "admin")
        admin.get_by_text("Manage workspace", exact=True).click()
        admin.locator(".memberRow").first.wait_for()
        admin.get_by_text("Investigation metrics · 24 hours", exact=True).click()
        expect(admin.get_by_text("p95 first evidence", exact=False)).to_be_visible()
        audit(admin, "admin")
        if os.getenv("SMOKE_WRITES") == "1":
            assert os.environ.get("COMPOSE_PROJECT_NAME", "").startswith("tracedot-qa")
            approver = page()
            login(approver, "approver")
            for p in [a, approver, admin]:
                p.locator(".queueItem").filter(has_text="#0482").click()
                p.locator(".caseHead").filter(has_text="0482").wait_for()
            assert a.get_by_label("Internal response draft").is_editable(), (
                "This walkthrough requires a fresh QA database with case 0482 in review."
            )
            field = a.get_by_label("Internal response draft")
            field.fill("We are reviewing the payment record.")
            start = perf_counter()
            approver.get_by_label("Add an internal note").fill("Check updated evidence.")
            approver.get_by_text("Add note", exact=True).click()
            a.get_by_text("Keep my text", exact=True).wait_for()
            print("Live conflict latency ms", round((perf_counter() - start) * 1000))
            expect(field).to_have_value("We are reviewing the payment record.")
            a.get_by_text("Keep my text", exact=True).click()
            a.get_by_text("Save draft", exact=True).click()
            approver.get_by_text("Queue approval", exact=True).click()
            admin.locator(".caseHead .approved").wait_for()
            # A parallel case refresh can briefly hold the row the dispatcher skips.
            for _ in range(3):
                with admin.expect_response(
                    lambda response: (
                        response.url.split("?")[0].endswith("/simulator/helpdesk/dispatch")
                        and response.request.method == "POST"
                    )
                ) as delivery:
                    admin.get_by_text("Dispatch approved follow-up", exact=True).click()
                dispatch = delivery.value.json()
                if dispatch["status"] != "empty":
                    break
            assert dispatch["status"] == "sent" and dispatch["simulated"]
            a.locator(".caseHead .linked").wait_for()
            approver.get_by_text("Sign out", exact=True).click()
            print("Three-role simulated workflow passed")
        for p in [admin, a]:
            p.get_by_text("Sign out", exact=True).click()
            p.locator(".loginCard").wait_for()
        browser.close()
        assert not errors, errors
        assert not violations, "Accessibility violations"
        print("Browser checks passed")


if __name__ == "__main__":
    main()
