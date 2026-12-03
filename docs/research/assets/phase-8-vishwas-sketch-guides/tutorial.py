"""R3: turn a draft's sketch screens into a tutorial with Krama's own pieces, and no LLM call.

    uv run --project backend python docs/research/assets/phase-8-vishwas-sketch-guides/tutorial.py [task ...]

What a sketch guide would reuse, the way a replay ("do it for me", reverify) runs stored steps:

1. The sketch pages are served from a made-up origin (`https://sketch.krama.invalid`) by Playwright route
   interception: nothing reaches the network, so the SSRF guard has nothing to say. Any other request aborts.
2. Krama's rrweb recorder (`RRWebRecorder`) records the browser.
3. Krama's step executor (`ActionExecutor`) does each step by role and name, exactly like a replay: a select is
   a click on the item's button, a toggle a click on its switch, a type a fill.
4. Each step keeps its box, scroll, timing and a screenshot taken right before acting (the video's frame).

Writes tutorials/<task>/workflow.json (the stored-workflow shape the compiler reads), screenshots.json,
<seq>.png and the rrweb events (not committed: tutorials/*/recording.json), plus results/tutorial-<task>.json.
"""

import asyncio
import json
import sys
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from common import HERE, load, save

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))

from app.agent.executor import ActionExecutor
from app.contracts_gen.common_schema import Action, Target
from app.observer.rrweb import RRWebRecorder
from playwright.async_api import Route, async_playwright

ORIGIN = "https://sketch.krama.invalid"
SCREENS = HERE / "screens"
OUT = HERE / "tutorials"
ROLES = {"toggle": "switch", "text_field": "textbox", "tab": "tab"}


def target_of(draft: dict[str, Any], step: dict[str, Any]) -> tuple[Action, Target]:
    screen = next(s for s in draft["screens"] if s["id"] == step["screen_id"])
    item = next((i for i in screen["items"] if i["label"] == step["target"]), None)
    kind = item["kind"] if item else "menu_item"  # a sidebar entry
    role = ROLES.get(kind, "button")
    if step["action"] == "type":
        return Action(type="fill", value=step["value"] or "example"), Target(
            role="textbox", name=step["target"]
        )
    return Action(type="click"), Target(role=role, name=step["target"])


async def run(task: str) -> dict[str, Any]:
    draft = load(f"drawn-{task}.json")["draft"]  # repaired by render.py
    out = OUT / task
    out.mkdir(parents=True, exist_ok=True)
    steps: list[dict[str, Any]] = []
    shots: dict[int, str] = {}
    t0 = time.perf_counter()

    async def serve(route: Route) -> None:
        path = urlsplit(route.request.url).path.strip("/")
        file = SCREENS / f"{path}.html"
        if path.count("/") == 1 and file.is_file():
            await route.fulfill(
                status=200,
                content_type="text/html",
                body=file.read_text(encoding="utf-8"),
            )
        else:
            await route.abort()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1280, "height": 800})
        await context.route(
            "**/*", lambda route: route.abort()
        )  # nothing leaves the browser...
        await context.route(
            f"{ORIGIN}/**", serve
        )  # ...but the sketch pages (last route wins)
        recorder = RRWebRecorder()
        await recorder.start(context)
        page = await context.new_page()
        await page.goto(f"{ORIGIN}/{task}/{draft['screens'][0]['id']}")
        await page.wait_for_timeout(800)
        executor = ActionExecutor(page)
        for seq, step in enumerate(draft["steps"], 1):
            action, target = target_of(draft, step)
            shot = out / f"{seq}.png"

            async def ready(shot: Path = shot) -> None:
                await page.screenshot(path=str(shot))

            url_before = page.url
            result = await executor.execute(
                action, target, instruction=step["instruction"], on_ready=ready
            )
            await page.wait_for_timeout(700)
            start = recorder.get_relative_ms(int(result.started_at.timestamp() * 1000))
            steps.append(
                {
                    "id": str(uuid.uuid4()),
                    "seq": seq,
                    "action": action.model_dump(exclude_none=True),
                    "target": {
                        "role": target.role,
                        "name": target.name,
                        "bbox": list(result.bbox) if result.bbox else None,
                        "scroll": result.scroll.model_dump() if result.scroll else None,
                    },
                    "instruction_text": step["instruction"],
                    "start_ms": start,
                    "end_ms": start + result.duration_ms,
                    "timing": {"start_ms": start, "end_ms": start + result.duration_ms},
                    "risk": "high" if step["risky"] else "low",
                    "ok": result.ok,
                    "error": result.error.model_dump() if result.error else None,
                    "url_before": urlsplit(url_before).path,
                    "url_after": urlsplit(page.url).path,
                }
            )
            if shot.is_file():
                shots[seq] = str(shot)
            print(
                task,
                seq,
                result.ok,
                target.role,
                repr(target.name),
                "->",
                urlsplit(page.url).path,
            )
        events = await recorder.stop()
        await browser.close()

    workflow = {
        "id": str(uuid.uuid4()),
        "title": draft["title"],
        "task": draft["title"],
        "viewport": {"width": 1280, "height": 800, "device_scale_factor": 1.0},
        "steps": [
            {
                k: v
                for k, v in s.items()
                if k not in ("ok", "error", "url_before", "url_after")
            }
            for s in steps
        ],
    }
    (out / "workflow.json").write_text(
        json.dumps(workflow, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out / "screenshots.json").write_text(
        json.dumps(shots, indent=2) + "\n", encoding="utf-8"
    )
    (out / "recording.json").write_text(json.dumps(events), encoding="utf-8")
    summary = {
        "task": task,
        "steps": len(steps),
        "ok": sum(s["ok"] for s in steps),
        "changed_page": sum(s["url_before"] != s["url_after"] for s in steps),
        "failures": [
            (s["seq"], s["target"]["name"], s["error"]) for s in steps if not s["ok"]
        ],
        "rrweb_events": len(events),
        "seconds": round(time.perf_counter() - t0, 1),
        "llm_calls": 0,
    }
    save(f"tutorial-{task}.json", summary)
    return summary


async def main(tasks: list[str]) -> None:
    for task in tasks:
        summary = await run(task)
        print(
            {k: v for k, v in summary.items() if k != "failures"}, summary["failures"]
        )


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["windows", "android", "tv", "tv-2022", "trello"]))
