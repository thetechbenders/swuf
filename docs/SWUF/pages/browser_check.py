"""Exercise the rendered site in isolated Chromium contexts over loopback."""

from contextlib import contextmanager, suppress
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import re
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


ROUTES = {
    "": "Shockwave Unified Firmware",
    "compatibility/": "Compatibility and recovery",
    "hardware/": "System architecture",
    "hardware/thermal/": "Heated bed and power",
    "firmware/": "Firmware behavior",
    "engineering/": "Engineering and qualification",
    "support/": "Support and known issues",
    "contribute/": "Contributing and licensing",
}


class QuietHandler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def handle(self):
        # Chromium can close a keep-alive socket when its context finishes.
        with suppress(BrokenPipeError, ConnectionResetError):
            super().handle()

    def log_message(self, *_):
        pass


class PreviewServer(ThreadingHTTPServer):
    request_queue_size = 32


@contextmanager
def preview(directory):
    with PreviewServer(("127.0.0.1", 0), partial(QuietHandler, directory=directory)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def inspect(browser, base, published, device=None):
    size = device or {"viewport": {"width": 1440, "height": 1020}}
    context = browser.new_context(**size, color_scheme="dark" if device else "light",
                                  service_workers="block")
    unexpected = []
    responses = []
    observed = []

    def observe(request):
        if request.url.startswith(base):
            observed.append(request.url)
        else:
            unexpected.append(urlsplit(request.url).hostname or "<non-HTTP origin>")

    # Only intercept outside the preview prefix. Same-origin resources load normally.
    context.route(re.compile(rf"^(?!{re.escape(base)})https?://"),
                  lambda route: route.abort())
    context.on("request", observe)
    page = context.new_page()
    page.on("pageerror", lambda error: responses.append(type(error).__name__))
    page.on("response", lambda response: responses.append(response.status)
            if response.status >= 400 else None)

    for route, title in ROUTES.items():
        response = page.goto(base + route, wait_until="load", timeout=10000)
        if response.status != 200:
            raise ValueError(f"browser route failed: {route or '/'} HTTP {response.status}")
        heading = page.locator("article h1")
        expect(heading).to_have_count(1)
        expect(heading).to_contain_text(title, use_inner_text=True)
        expect(page.locator("html")).to_have_attribute("lang", "en")
        if not page.evaluate("document.documentElement.scrollWidth <= innerWidth"):
            raise ValueError(f"browser horizontal overflow: {route or '/'}")
        if published:
            expect(page.locator('link[rel="canonical"]')).to_have_attribute("href", published + route)

    page.goto(base, wait_until="load", timeout=10000)
    if device:
        expect(page.locator("body")).to_have_attribute("data-md-color-scheme", "slate")
        page.locator("header label[for='__drawer']").click()
        page.locator(".md-nav--primary").get_by_role(
            "link", name=ROUTES["support/"], exact=True
        ).click()
        expect(page.locator("article h1")).to_contain_text(ROUTES["support/"])
        page.locator("label[title='Switch to light mode']:visible").click()
        expect(page.locator("body")).to_have_attribute("data-md-color-scheme", "default")
        page.goto(base, wait_until="load", timeout=10000)
        page.locator("header label.md-header__button[for='__search']").click()
    else:
        page.keyboard.press("Tab")
        expect(page.locator(":focus")).to_contain_text("Skip to content")

    query = page.locator("[data-md-component=search-query]")
    query.click()
    expect(page.locator(".md-search-result__meta")).to_have_text(
        "Type to start searching", timeout=10000
    )
    query.press_sequentially("thermal protector", delay=45)
    results = page.locator(".md-search-result__item")
    results.first.wait_for(timeout=10000)
    hits = results.count()
    results.first.locator("a").first.click()
    page.wait_for_load_state("load", timeout=10000)
    if not page.url.startswith(base):
        raise ValueError("browser search opened a route outside the documentation site")

    if published:
        page.goto(base + "404.html", wait_until="load", timeout=10000)
        expect(page.locator("article")).to_contain_text("404")

    context.close()
    if unexpected or responses:
        raise ValueError(f"browser request boundary failed: {unexpected}; errors: {responses}")
    return {"pages": len(ROUTES), "search_results": hits, "requests": len(observed),
            "external_requests": 0, "page_and_http_errors": 0}


def check_browser(project, root, site_url):
    with sync_playwright() as play:
        browser = play.chromium.launch(args=[
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", "--no-proxy-server"
        ])
        try:
            results = {"chromium": browser.version}
            if root:
                with preview(root) as origin:
                    results["root_desktop"] = inspect(browser, origin + "/", None)
            with preview(project.parent) as origin:
                base = origin + "/swuf/"
                results["project_desktop"] = inspect(browser, base, site_url)
                results["project_mobile"] = inspect(browser, base, site_url, play.devices["iPhone 13"])
            return results
        finally:
            browser.close()
