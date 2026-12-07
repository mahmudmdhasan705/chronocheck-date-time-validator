"""Optional browser test of the web interface (needs Playwright + Chromium).

Start the application first (make run), then in another terminal:

    .venv/bin/pip install playwright
    .venv/bin/playwright install chromium
    .venv/bin/python tests/ui_smoke_check.py

Environment variables:  UI_URL (default http://127.0.0.1:5000/),
                        SCREENSHOT_DIR (save screenshots there).
It types into the real page, clicks the real buttons and checks what the
page shows, so the answers come from the compiled Flex/Bison/C parser.
"""
import os
import sys
from playwright.sync_api import sync_playwright
URL = os.environ.get("UI_URL", "http://127.0.0.1:5000/")
SHOTS = os.environ.get("SCREENSHOT_DIR")   # optional: save screenshots here
results = []

def shot(page, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=os.path.join(SHOTS, name), full_page=True)

def check(name, cond):
    results.append((name, bool(cond))); print(("PASS " if cond else "FAIL ") + name)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    pg.on("console", lambda m: errors.append(m.text) if (m.type == "error" and "400" not in m.text) else None)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(URL)
    check("title is Date-Time Validator", pg.title() == "Date-Time Validator")
    check("h1 text", pg.inner_text("h1") == "Date-Time Validator")

    # --- DATE: valid leap-year date
    pg.fill("#date-input", "29-02-2024"); pg.click("#panel-date button[type=submit]")
    pg.wait_for_selector("#result-date .result-card")
    txt = pg.inner_text("#result-date")
    check("date valid badge", pg.inner_text("#result-date .badge") == "VALID")
    for s in ["Leap Year", "YES", "February", "29", "Thursday", "60", "366", "29-02-2024"]:
        check(f"valid date shows {s!r}", s.lower() in txt.lower())
    shot(pg, "desktop_date_valid.png")

    # --- DATE: invalid leap year
    pg.fill("#date-input", "29-02-2025"); pg.press("#date-input", "Enter")
    pg.wait_for_function("document.querySelector('#result-date .badge').textContent==='INVALID'")
    txt = pg.inner_text("#result-date")
    check("invalid date explanation", "February 2025 has only 28 days" in txt and "Invalid day" in txt)
    check("invalid date hides leap facts", "Total Days in the Year" not in txt)
    pg.click("#result-date summary")
    check("analysis shows tokens", "DATE_KW" in pg.inner_text("#result-date") and "NUMBER" in pg.inner_text("#result-date"))
    shot(pg, "desktop_date_invalid.png")

    # --- DATE: incorrect format
    pg.fill("#date-input", "12-05/2025"); pg.click("#panel-date button[type=submit]")
    pg.wait_for_function("document.querySelector('#result-date .problem-title') && document.querySelector('#result-date .problem-title').textContent==='Incorrect format'")
    check("format error shows parser message", "Parser message" in pg.inner_text("#result-date"))

    # --- DATE: invalid month, via example chip
    pg.click("#panel-date .chip[data-value='12-13-2025']")
    pg.wait_for_function("document.querySelector('#result-date').textContent.includes('Month 13')")
    check("chip fills input and validates", pg.input_value("#date-input") == "12-13-2025")

    # --- Clear
    pg.click("#panel-date [data-action=clear]")
    check("clear empties input", pg.input_value("#date-input") == "")
    check("clear removes result", pg.inner_text("#result-date").strip() == "")

    # --- empty submit
    pg.click("#panel-date button[type=submit]")
    pg.wait_for_selector("#result-date .result-card")
    check("empty input shows message", "Please enter a value" in pg.inner_text("#result-date"))

    # --- TIME tab
    pg.click("#tab-time")
    check("time panel visible", pg.is_visible("#panel-time") and not pg.is_visible("#panel-date"))
    check("url hash updated", pg.evaluate("location.hash") == "#time")
    pg.fill("#time-input", "10:30 PM"); pg.click("#panel-time button[type=submit]")
    pg.wait_for_selector("#result-time .result-card")
    txt = pg.inner_text("#result-time")
    check("time valid", pg.inner_text("#result-time .badge") == "VALID" and "12-hour" in txt and "22:30" in txt)
    shot(pg, "desktop_time_valid.png")
    pg.fill("#time-input", "23:45"); pg.press("#time-input", "Enter")
    pg.wait_for_function("document.querySelector('#result-time').textContent.includes('11:45 PM')")
    check("24-hour detected", "24-hour" in pg.inner_text("#result-time"))
    pg.fill("#time-input", "25:70"); pg.press("#time-input", "Enter")
    pg.wait_for_function("document.querySelector('#result-time .badge').textContent==='INVALID'")
    txt = pg.inner_text("#result-time")
    check("invalid time lists hour+minute", "Hour 25" in txt and "Minute 70" in txt)
    pg.fill("#time-input", "13:30 PM"); pg.press("#time-input", "Enter")
    pg.wait_for_function("document.querySelector('#result-time').textContent.includes('12-hour format')")
    check("invalid 12h explained", "Hour 13 is invalid for 12-hour format" in pg.inner_text("#result-time"))
    pg.fill("#time-input", "10:"); pg.press("#time-input", "Enter")
    pg.wait_for_function("document.querySelector('#result-time').textContent.includes('incomplete')")
    check("invalid time format", "Could not be detected" in pg.inner_text("#result-time"))
    shot(pg, "desktop_time_invalid.png")

    # --- XSS safety
    pg.fill("#time-input", "<img src=x onerror=window.__xss=1>"); pg.press("#time-input", "Enter")
    pg.wait_for_function("document.querySelector('#result-time .badge').textContent==='INVALID'")
    pg.wait_for_timeout(300)
    check("no script injection", pg.evaluate("window.__xss") is None)

    # --- keyboard tab navigation
    pg.focus("#tab-time"); pg.keyboard.press("ArrowLeft")
    check("arrow key switches tab", pg.get_attribute("#tab-date", "aria-selected") == "true")

    # --- mobile
    m = b.new_page(viewport={"width": 375, "height": 740}, device_scale_factor=2)
    m.goto(URL)
    m.fill("#date-input", "31-04-2025"); m.click("#panel-date button[type=submit]")
    m.wait_for_selector("#result-date .result-card")
    m.click("#result-date summary")
    overflow = m.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check(f"mobile: no horizontal page scroll (overflow={overflow})", overflow <= 0)
    shot(m, "mobile_date_invalid.png")
    m.fill("#date-input", "15-08-2025"); m.press("#date-input", "Enter")
    m.wait_for_function("document.querySelector('#result-date .badge').textContent==='VALID'")
    overflow = m.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check(f"mobile valid: no horizontal scroll (overflow={overflow})", overflow <= 0)
    shot(m, "mobile_date_valid.png")

    check("no console/page errors", not errors)
    if errors: print(errors)
    b.close()
failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} of {len(results)} browser checks passed")
sys.exit(1 if failed else 0)
