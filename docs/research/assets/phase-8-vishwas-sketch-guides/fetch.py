"""R1b: open each official guide in Krama's own headless browser and take its text (no LLM call).

    uv run --project backend python docs/research/assets/phase-8-vishwas-sketch-guides/fetch.py

Reads the URLs from results/search-groq-lean-*.json (the first official source of each task), answers a consent
banner the way Krama does (ADR 0013), and keeps the text of `article`, else `main`, else `body`.

Writes results/fetch.json (sizes, title, bot check, images) and pages/<task>.txt. The page text is third-party
content: pages/ is not committed (.gitignore); this script rebuilds it.
"""

import asyncio
import sys
import time
from pathlib import Path
from typing import Any

from common import HERE, TASKS, is_official, load, save

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))

from app.agent.consent import clear_consent
from playwright.async_api import async_playwright

PAGES = HERE / "pages"
EXTRA = {
    # The page gpt-oss-120b chose (R1): it names 2022-and-newer TVs, which the lean search's US page doesn't.
    "tv-2022": "https://www.samsung.com/nz/support/tv-audio-video/how-to-connect-your-smart-tv-to-a-wifi-network/",
}
BOT_WORDS = (
    "captcha",
    "are you a robot",
    "client challenge",
    "access denied",
    "verify you are human",
)


def first_official(task: str) -> str:
    results = load("search-groq-lean-openai_gpt-oss-20b.json")["tasks"][task]
    official = TASKS[task]["official"]
    return next(s["url"] for s in results["sources"] if is_official(s["url"], official))


async def expand(page: Any, region: str) -> int:
    """Open collapsed sections inside the article: help sites hide each how-to's steps in an accordion.

    Opens every `<details>`, then clicks up to 25 collapsed buttons (`aria-expanded=false`) that aren't links
    off the page. Returns how many it opened. Tabs (Windows 11 / Windows 10) are left at their default.
    """
    opened = await page.locator(f"{region} details:not([open])").evaluate_all(
        "els => { els.forEach(e => e.open = true); return els.length; }"
    )
    buttons = page.locator(f"{region} [aria-expanded=false]:not(a[href^=http])")
    for i in range(min(await buttons.count(), 25)):
        button = buttons.nth(i)
        try:
            if (
                await button.get_attribute("aria-expanded") == "false"
                and await button.is_visible()
            ):
                await button.click(timeout=2_000)
                opened += 1
        except Exception:  # noqa: BLE001, S112 - a button that moved or hid is skipped
            continue
    await page.wait_for_timeout(500)
    root = page.locator(region).first
    shown = len(await root.inner_text())
    if len(await root.text_content() or "") > 2 * shown:
        # An accordion without ARIA (Samsung: a div and a span): show everything inside the article instead.
        await page.add_style_tag(
            content=f"{region} * {{ display: revert !important; visibility: visible !important;"
            " max-height: none !important; height: auto !important; overflow: visible !important; }"
        )
        opened += 100  # marks "un-hid by style" in the results
    return int(opened)


async def main() -> None:
    PAGES.mkdir(exist_ok=True)
    out: dict[str, Any] = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1280, "height": 800})
        targets = [(task, first_official(task)) for task in TASKS] + list(EXTRA.items())
        for task, url in targets:
            page = await context.new_page()
            t0 = time.perf_counter()
            try:
                response = await page.goto(
                    url, wait_until="domcontentloaded", timeout=30_000
                )
                try:
                    await page.wait_for_load_state("networkidle", timeout=10_000)
                except Exception:  # noqa: BLE001, S110 - a busy page still has its text
                    pass
                consent = await clear_consent(page)
                title = await page.title()
                region = "body"
                for selector in ("article", "main", "[role=main]"):
                    if await page.locator(selector).count():
                        region = selector
                        break
                root = page.locator(region).first
                visible_chars = len(await root.inner_text())
                expanded = await expand(page, region)
                text = await root.inner_text()
                hidden_chars = len(await root.text_content() or "")
                images = await page.locator(f"{region} img").evaluate_all(
                    "els => els.filter(e => e.naturalWidth > 200)"
                    ".map(e => ({alt: e.alt, w: e.naturalWidth, h: e.naturalHeight}))"
                )
                (PAGES / f"{task}.txt").write_text(text, encoding="utf-8")
                out[task] = {
                    "url": url,
                    "final_url": page.url,
                    "status": response.status if response else None,
                    "title": title,
                    "region": region,
                    "chars": len(text),
                    "chars_before_expanding": visible_chars,
                    "text_content_chars": hidden_chars,
                    "expanded": expanded,
                    "consent_clicks": consent,
                    "bot_check": any(
                        w in (title + text[:2000]).lower() for w in BOT_WORDS
                    ),
                    "images": images,
                    "seconds": round(time.perf_counter() - t0, 1),
                }
            except Exception as e:  # noqa: BLE001 - the spike records every failure
                out[task] = {"url": url, "error": f"{type(e).__name__}: {str(e)[:300]}"}
            finally:
                await page.close()
            print(
                task,
                {k: v for k, v in out[task].items() if k != "images"},
                len(out[task].get("images", [])),
            )
        await browser.close()
    print(save("fetch.json", out))


if __name__ == "__main__":
    asyncio.run(main())
