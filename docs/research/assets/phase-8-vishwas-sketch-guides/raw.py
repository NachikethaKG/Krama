"""R2c: the alternatives to the code template, for one screen: the LLM writes the HTML page, or an SVG scene.

    uv run --project backend python docs/research/assets/phase-8-vishwas-sketch-guides/raw.py [task] [screen]

Same input as render.py (one screen of results/draft-<task>.json). Measures tokens and time, then saves
screens-raw/<task>-<screen>.{html,svg,png} and a safety check: does the output carry script, event handlers or
outside URLs (the help page's text is untrusted, AGENTS.md §4)?
"""

import asyncio
import json
import re
import sys
import time
from pathlib import Path

from common import HERE, env, load, save
from pydantic import BaseModel, ConfigDict

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))

from app.llm.openai_compat import GROQ_MODELS, GROQ_URL, OpenAICompatProvider

OUT = HERE / "screens-raw"
UNSAFE = re.compile(
    r"<script|\son[a-z]+\s*=|javascript:|https?://|@import|<iframe|<object",
    re.IGNORECASE,
)


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid")

    markup: str


SYSTEM = {
    "html": (
        "Write one complete HTML page (inline CSS only, no script, no external URLs, no images) that draws "
        "this screen as a simple hand-drawn sketch on a white background: dark pen-like borders, a handwriting "
        "font, 1280x800 viewport. Every item must be a real button, switch or input whose accessible name is "
        "its label. Put the page in `markup`."
    ),
    "svg": (
        "Write one SVG (viewBox 0 0 1280 800, no script, no external URLs, no images) that draws this screen "
        "as a simple hand-drawn sketch on a white background: dark pen-like strokes, a handwriting font. Give "
        "each item a <g> with id equal to its label in lower-kebab-case and draw its label as text. Put the "
        "SVG in `markup`."
    ),
}


async def main(task: str, screen_id: str) -> None:
    from playwright.async_api import async_playwright

    llm = OpenAICompatProvider(GROQ_URL, env("GROQ_API_KEY"), list(GROQ_MODELS))
    draft = load(f"draft-{task}.json")["draft"]
    screen = next(s for s in draft["screens"] if s["id"] == screen_id)
    prompt = f"Device frame: {draft['frame']}\nScreen (JSON):\n{json.dumps(screen, ensure_ascii=False)}"
    OUT.mkdir(exist_ok=True)
    results = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1280, "height": 800})
        for kind, system in SYSTEM.items():
            t0 = time.perf_counter()
            result = await llm.generate(system=system, prompt=prompt, schema=Page)
            seconds = round(time.perf_counter() - t0, 1)
            markup = result.value.markup
            path = OUT / f"{task}-{screen_id}.{kind}"
            path.write_text(markup + "\n", encoding="utf-8")
            await page.set_content(
                markup if kind == "html" else f"<body style='margin:0'>{markup}</body>"
            )
            await page.screenshot(path=str(path.with_suffix(f".{kind}.png")))
            buttons = (
                await page.get_by_role("button").count()
                + await page.get_by_role("switch").count()
            )
            results[kind] = {
                "model": result.model,
                "seconds": seconds,
                "attempts": [
                    (a.model, a.status, a.tokens_in, a.tokens_out)
                    for a in result.attempts
                ],
                "chars": len(markup),
                "unsafe": sorted(
                    set(m.lower().strip() for m in UNSAFE.findall(markup))
                ),
                "clickable_by_role": buttons,
            }
            print(kind, results[kind])
            await asyncio.sleep(30)
        await browser.close()
    save(f"raw-{task}-{screen_id}.json", results)


if __name__ == "__main__":
    asyncio.run(main(*(sys.argv[1:3] if len(sys.argv) > 2 else ["windows", "s3"])))
