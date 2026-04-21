from playwright.sync_api import sync_playwright


def create_browser(headless=False):
    playwright = sync_playwright().start()
    browser = playwright.chromium.launch(
        headless=headless,
    )
    context = browser.new_context(
        viewport={"width": 1920, "height": 1080},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
    )
    page = context.new_page()

    try:
        from playwright_stealth import Stealth
        Stealth().apply_stealth_sync(page)
    except (ImportError, Exception):
        pass

    return playwright, browser, page
