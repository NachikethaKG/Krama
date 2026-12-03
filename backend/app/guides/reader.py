"""Read an official help page in Krama's own browser (ADR 0015 §2, spike R1b): no LLM call.

The consent banner is answered the way Krama always does (ADR 0013). Help sites hide each how-to's steps in
collapsed sections, so they are opened first: every `<details>`, up to 25 `aria-expanded=false` buttons, and
when the region still hides most of its text (an accordion without ARIA), a style that shows everything in it.

A page that shows a bot check is not read: Krama never solves one (ADR 0008); the guide uses the next official
result or gives no sketch. The text is third-party content: callers pass it to an LLM only as untrusted data.
"""

from contextlib import suppress
from dataclasses import dataclass
from typing import Protocol

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from app.agent.consent import clear_consent
from app.agent.session import PlaywrightSession, SessionConfig

MAX_CHARS = 20_000
BOT_WORDS = ("captcha", "are you a robot", "client challenge", "access denied", "verify you are human")


@dataclass(frozen=True)
class PageText:
    url: str
    """Where the page ended up (after redirects)."""
    title: str
    text: str


class PageUnreadableError(Exception):
    """The page didn't open, showed a bot check, or had no text."""


class PageReader(Protocol):
    async def read(self, url: str) -> PageText: ...


class BrowserPageReader:
    def __init__(self, *, timeout_ms: int = 30_000) -> None:
        self._timeout_ms = timeout_ms

    async def read(self, url: str) -> PageText:
        config = SessionConfig(base_url=url, navigation_timeout_ms=self._timeout_ms, action_timeout_ms=2_000)
        async with PlaywrightSession(config) as session:
            page = session.page
            try:
                await page.goto(url, wait_until="domcontentloaded")
            except PlaywrightError as e:
                raise PageUnreadableError(f"Couldn't open {url}") from e
            with suppress(PlaywrightError):  # a busy page still has its text
                await page.wait_for_load_state("networkidle", timeout=10_000)
            await clear_consent(page)
            title = await page.title()
            region = await _region(page)
            await expand(page, region)
            text = (await page.locator(region).first.inner_text()).strip()
            if any(w in (title + text[:2000]).lower() for w in BOT_WORDS):
                raise PageUnreadableError("The page shows a bot check")
            if len(text) < 200:
                raise PageUnreadableError("The page has no guide text")
            return PageText(url=page.url, title=title.strip(), text=text[:MAX_CHARS])


async def _region(page: Page) -> str:
    for selector in ("article", "main", "[role=main]"):
        if await page.locator(selector).count():
            return selector
    return "body"


async def expand(page: Page, region: str) -> int:
    """Open the collapsed sections inside `region`. Returns how many it opened (100 more if it had to show
    everything by style)."""
    opened = int(
        await page.locator(f"{region} details:not([open])").evaluate_all(
            "els => { els.forEach(e => e.open = true); return els.length; }"
        )
    )
    buttons = page.locator(f"{region} [aria-expanded=false]:not(a[href^=http])")
    for i in range(min(await buttons.count(), 25)):
        button = buttons.nth(i)
        try:
            if await button.get_attribute("aria-expanded") == "false" and await button.is_visible():
                await button.click(timeout=2_000)
                opened += 1
        except PlaywrightError:
            continue  # a button that moved or hid is skipped
    await page.wait_for_timeout(500)
    root = page.locator(region).first
    shown = len(await root.inner_text())
    if len(await root.text_content() or "") > 2 * shown:
        # An accordion without ARIA (Samsung: a div and a span): show everything inside the region.
        await page.add_style_tag(
            content=f"{region} * {{ display: revert !important; visibility: visible !important;"
            " max-height: none !important; height: auto !important; overflow: visible !important; }"
        )
        opened += 100
    return opened
