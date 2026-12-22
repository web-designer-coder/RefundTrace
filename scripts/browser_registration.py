"""Exercise registration, session revocation and policy management on a disposable stack."""

import os
import secrets
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from scripts.onboarding_demo import pdf_bytes
from scripts.release_check import ROOT, origin, run


def main():
    if not os.getenv("COMPOSE_PROJECT_NAME", "").startswith("tracedot-qa-") or origin.endswith(
        ":3310"
    ):
        raise SystemExit("Use a disposable QA release on a separate port.")
    credentials = dict(
        line.split()
        for line in run(
            "run", "--rm", "--no-deps", "-T", "migrate", "cat", "/app/accounts/accounts.txt"
        )
        .decode()
        .splitlines()
    )
    name = "check_" + uuid4().hex[:12]
    password = secrets.token_urlsafe(24)
    errors = []
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel=os.getenv("BROWSER_CHANNEL") or None)
        admin = browser.new_page(viewport={"width": 1440, "height": 900}, bypass_csp=True)
        user = browser.new_page(viewport={"width": 320, "height": 650}, bypass_csp=True)
        for page in [admin, user]:
            page.set_default_timeout(15000)
            page.on("pageerror", lambda err: errors.append(type(err).__name__))
            page.goto(origin)
            page.get_by_role("link", name="Review a case").click()
            page.get_by_label("Username", exact=True).wait_for()

        def audit(page, label):
            page.add_script_tag(path=str(ROOT / "web/node_modules/axe-core/axe.min.js"))
            violations = page.evaluate(
                """async()=> (await axe.run({runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>[v.id,v.nodes.map(n=>n.target)])"""
            )
            if violations:
                errors.append([label, violations])
            if page.evaluate("document.documentElement.scrollWidth>innerWidth"):
                errors.append(
                    [
                        label,
                        "horizontal overflow",
                        page.evaluate("document.documentElement.scrollWidth"),
                    ]
                )

        def login(page, username, secret):
            page.get_by_label("Username", exact=True).fill(username)
            page.get_by_label("Password", exact=True).fill(secret)
            page.get_by_text("Continue securely").click()

        login(admin, "admin", credentials["admin"])
        admin.get_by_text("Manage workspace", exact=True).click()
        admin.get_by_text("Invite a reviewer", exact=True).click()
        admin.get_by_label("New username").fill(name)
        admin.get_by_text("Create invitation", exact=True).click()
        code = admin.get_by_label("One-time code").input_value()
        admin.get_by_text("Hide code", exact=True).click()
        audit(user, "login")
        user.get_by_role("link", name="Sign up").click()
        user.get_by_label("Invitation code").wait_for()
        audit(user, "registration")
        user.get_by_label("Username", exact=True).fill(name)
        user.get_by_label("Invitation code").fill(code)
        user.get_by_label("Password", exact=True).fill(password)
        user.get_by_label("Confirm password").fill(password + "x")
        user.get_by_text("Create account", exact=True).click()
        expect(user.get_by_role("alert").filter(has_text="Passwords do not match")).to_be_visible()
        user.get_by_label("Confirm password").fill(password)
        user.get_by_text("Create account", exact=True).click()
        user.get_by_text("Account created.", exact=False).wait_for()
        login(user, name, password + "x")
        user.get_by_text("Invalid username or password").wait_for()
        login(user, name, password)
        user.locator(".caseHead").wait_for()
        user.reload()
        user.locator(".caseHead").wait_for()
        search = user.get_by_label("Find a case")
        search.fill("no-existing-match")
        expect(user.locator(".caseHead")).to_have_count(0)
        expect(user.get_by_text("Across 0 cases")).to_be_visible()
        search.fill("0471")
        expect(user.get_by_text("Ticket #0471", exact=True)).to_be_visible()
        user.locator(".queueFilter select").select_option("hold")
        expect(user.locator(".caseHead")).to_have_count(0)
        search.fill("")
        user.locator(".caseHead .hold").wait_for()
        user.locator(".queueFilter select").select_option("all")
        search.fill("0475")
        user.locator(".caseHead .superseded").wait_for()
        expect(user.get_by_text("Claim case", exact=True)).to_be_disabled()
        expect(user.get_by_label("Internal response draft")).to_be_disabled()
        audit(user, "narrow reviewer")
        admin.reload()
        admin.get_by_text("Manage workspace", exact=True).click()
        member = admin.locator(".memberRow").filter(has_text=name)
        member.get_by_text("Suspend", exact=True).click()
        member.get_by_text("Reactivate", exact=True).wait_for()
        user.get_by_text("Continue securely").wait_for()
        login(user, name, password)
        user.get_by_text("Membership required").wait_for()
        member.get_by_text("Reactivate", exact=True).click()
        member.get_by_text("Suspend", exact=True).wait_for()
        login(user, name, password)
        user.locator(".caseHead").wait_for()
        user.get_by_text("Sign out", exact=True).click()
        user.get_by_text("Continue securely").wait_for()
        user.reload()
        user.get_by_text("Continue securely").wait_for()
        print(
            "Invitation, registration, login, filters, suspension, reactivation and sign-out passed.",
            flush=True,
        )
        admin.get_by_text("Add policy PDF", exact=True).click()
        admin.get_by_label("Policy title").fill("Synthetic review policy")
        admin.get_by_label("Policy key").fill(name.replace("_", "-"))
        admin.get_by_label("PDF file").set_input_files(
            {
                "name": "review.pdf",
                "mimeType": "application/pdf",
                "buffer": pdf_bytes(
                    ["REFUND REVIEW", "Check the payment ledger before drafting a reply.", name]
                ),
            }
        )
        admin.get_by_text("Queue PDF", exact=True).click()
        admin.get_by_text("Publish PDF version", exact=True).wait_for()
        expect(admin.get_by_label("Extracted text from page 1")).to_contain_text(name)
        admin.get_by_text("Reprocess PDF", exact=True).click()
        admin.get_by_text("Extraction queued again.").wait_for()
        admin.get_by_text("Publish PDF version", exact=True).click()
        admin.get_by_text("Policy published and effective.").wait_for()
        admin.get_by_text("Retire PDF version", exact=True).click()
        admin.get_by_text("Policy version retired.").wait_for()
        print("PDF upload, preview, reprocess, publish and retire passed.", flush=True)
        browser.close()
        assert not errors, errors
        print("Registration accessibility and layout checks passed.")


if __name__ == "__main__":
    main()
