"""Run on a disposable demo database. Set BASE_URL to change the server."""
import os
import uuid

from playwright.sync_api import expect, sync_playwright


def exercise(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 844})
    page.set_default_timeout(6000)
    page.goto(os.getenv("BASE_URL", "http://localhost:8080"))

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def fits():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    click("Bopodi")
    expect(page.get_by_label("Ward", exact=True)).to_have_value("3")
    page.get_by_label("Status", exact=True).select_option("Pending")
    page.locator("tbody tr").first.wait_for()
    fits()
    click("Add grievance")
    name = "Demo " + "".join(chr(65 + n % 26) for n in uuid.uuid4().bytes[:6])
    page.get_by_label("Citizen name").fill(name)
    page.get_by_label("Mobile number").fill("0000000000")
    page.locator("dialog select").nth(1).select_option("Roads")
    page.locator("dialog select").nth(2).select_option("Neutral")
    page.locator("textarea").fill("Test crossing")
    page.reload()
    click("Add grievance")
    expect(page.get_by_label("Citizen name")).to_have_value(name)
    click("Save grievance")
    click("Replay request")
    expect(page.locator("dialog").get_by_role("status")).to_contain_text("No duplicate")
    click("View tracker")
    page.get_by_label("Search").fill(name)
    expect(page.locator("tbody tr")).to_have_count(1)
    click("Resolve")
    click(name)
    expect(page.locator("dialog")).to_contain_text("Resolved")
    click("Close")
    click("Reports")
    page.get_by_label("Ward", exact=True).select_option("3")
    page.locator(".ring").wait_for()
    fits()
    click("Sign out")
    click("Viewer demo")
    click("Grievances")
    page.locator("tbody tr").first.wait_for()
    expect(page.get_by_text("Add grievance")).to_have_count(0)
    page.context.close()
    print(f"{width}px passed")


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM") or None)
    for viewport in [375, 1440]:
        exercise(browser, viewport)
    browser.close()
