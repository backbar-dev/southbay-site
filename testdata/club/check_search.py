"""Run with a public_demo.py export directory as the only argument."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright


def early_choices(page, origin):
    # Both tasks keep their ticks without loading the normal site’s feeds.
    for path, selector, checked in (
        ("/handbook/booking-club-boats/", 'input[value="training sail"]', True),
        ("/racing/regatta-2027/", 'input[name="race-day"]', False),
    ):
        page.goto(origin + path)
        choice = page.locator(selector).first
        choice.set_checked(checked)
        page.reload()
        expect(choice).to_be_checked(checked=checked)


def visit(browser, origin, width):
    page = browser.new_page(viewport={"width": width, "height": 800},
                            reduced_motion="reduce", service_workers="block")
    page.goto(origin + "/")
    expect(page.locator(".sb-poster img")).to_be_visible()
    expect(page.get_by_role("link", name="Visit the Front desk")).to_have_attribute("href", "/handbook/")
    page.keyboard.press("/")
    search = page.locator(".hb-search-input:focus")
    expect(search).to_have_count(1)
    box = page.locator(".hb-search:has(input:focus)")
    options = box.get_by_role("option")
    # The public drawer has the text of all three pages, including words
    # outside the task labels. Search must work without another request.
    page.context.set_offline(True)
    # Enter opens the first match. Broad queries still select each app.
    register = "https://register.demo.backbar.run"
    bookings = "https://bookings.demo.backbar.run/bookings"
    for query, destination in (
        ("sail", bookings),
        ("booking", bookings),
        ("register", register + "/assets"),
        ("reserve a dinghy", register + "/assets?category=dinghy&status=Available"),
        ("book a sail", register + "/assets?category=dinghy&status=Available"),
        ("dinghy booking", register + "/assets?category=dinghy&status=Available"),
        ("save a plan", bookings),
        ("my reservations", register + "/reservations"),
    ):
        search.fill(query)
        expect(options.first.locator("a")).to_have_attribute("href", destination)
    search.fill("sail loft")
    expect(options.filter(has_text="Dinghy gear checklist")).to_have_count(1)
    search.fill("Sunday 24")
    expect(options.filter(has_text="Race-day timetable")).to_have_count(1)
    search.fill("fictional details")
    expect(options.filter(has_text="Front desk")).to_have_count(1)
    search.fill("zzzzzzz")
    expect(box.get_by_role("status")).to_contain_text("No task or page matches")
    search.evaluate("""input => {
        input.value = 'Brannock';
        input.dispatchEvent(new Event('input'));
        input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
    }""")
    expect(page.locator('.hb-search-input[aria-expanded=true]')).to_have_count(0)
    page.context.set_offline(False)
    page.keyboard.press("/")
    search.fill("Brannock Point")
    expect(options.first).to_be_visible()
    search.press("ArrowDown")
    expect(box.locator('[aria-selected=true]')).to_be_visible()
    search.fill("")
    expect(search).to_have_attribute("aria-expanded", "false")
    search.press("ArrowDown")
    search.press("Enter")
    expect(page).to_have_url(origin + "/")
    assert search.get_attribute("aria-activedescendant") is None
    search.fill("regatta")
    expect(options.first).to_be_visible()
    search.press("ArrowUp")
    expect(options.last).to_have_attribute("aria-selected", "true")
    regatta = options.filter(has_text="Race-day timetable")
    expect(regatta).to_be_visible()
    for _ in range(options.count()):
        search.press("ArrowDown")
        if regatta.get_attribute("aria-selected") == "true":
            break
    expect(regatta).to_have_attribute("aria-selected", "true")
    search.press("Enter")
    page.wait_for_url("**/racing/regatta-2027/**", timeout=5000)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    with page.expect_download() as handout:
        page.get_by_role("link", name="Both days (TXT)").click()
    assert handout.value.suggested_filename == "visitor-handout.txt"
    assert "Brannock Point Regatta 2027" in handout.value.path().read_text()

    page.goto(origin + "/handbook/")
    page.evaluate("document.fonts.ready")
    for name, path in (("Reserve a dinghy", "/assets?category=dinghy&status=Available"),
                       ("My reservations", "/reservations")):
        action = page.get_by_role("main").get_by_role("link", name=name, exact=True)
        expect(action).to_have_attribute("href", register + path)
        expect(action).to_be_in_viewport(ratio=1)
        if width in (320, 390):
            # The fixed phone bar can cover a link still inside the viewport.
            rect = action.bounding_box()
            assert rect["y"] + rect["height"] <= page.locator(".sb-apps").bounding_box()["y"]
    early_choices(page, origin)
    print(width, "PASS", page.url)
    page.close()


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    assert (root / "index.html").is_file() and (root / "handbook" / "index.html").is_file()
    handler = partial(SimpleHTTPRequestHandler, directory=root)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch()
        for size in (390, 1280, 320):
            visit(browser, "http://127.0.0.1:" + str(server.server_port), size)
        browser.close()
        server.shutdown()
