"""R5: a hybrid guide: the public part of a site recorded for real, the signed-in part as sketch screens.

    uv run --project backend python docs/research/assets/phase-8-vishwas-sketch-guides/hybrid.py

One browser, one rrweb recording, no LLM call, no account:

1. real: open trello.com (consent banner answered the ADR 0013 way), then "Log in": the sign-in wall;
2. hand-over: one step done by the user ("Sign in to your Trello account"), stored like a takeover step
   (`performed_by: human`, ADR 0008), with no element and no click;
3. sketch: the Trello sketch screens (render.py) from the made-up origin, steps as in tutorial.py.

Never types into the sign-in form. Writes tutorials/trello-hybrid/ like tutorial.py.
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


async def main() -> None:
    from app.agent.consent import clear_consent
    from app.agent.executor import ActionExecutor
    from app.contracts_gen.common_schema import Action, Target
    from app.observer.rrweb import RRWebRecorder
    from playwright.async_api import Route, async_playwright
    from tutorial import ORIGIN, SCREENS, target_of

    draft = load("drawn-trello.json")["draft"]
    out = HERE / "tutorials" / "trello-hybrid"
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
        await context.route(f"{ORIGIN}/**", serve)
        recorder = RRWebRecorder()
        await recorder.start(context)
        page = await context.new_page()
        executor = ActionExecutor(page)

        async def do(
            seq: int, action: Action, target: Target | None, text: str, part: str
        ) -> dict[str, Any]:
            shot = out / f"{seq}.png"

            async def ready() -> None:
                await page.screenshot(path=str(shot))

            result = await executor.execute(
                action, target, instruction=text, on_ready=ready
            )
            await page.wait_for_timeout(1500)
            if not shot.is_file():
                await page.screenshot(path=str(shot))
            shots[seq] = str(shot)
            start = recorder.get_relative_ms(int(result.started_at.timestamp() * 1000))
            step = {
                "id": str(uuid.uuid4()),
                "seq": seq,
                "action": action.model_dump(exclude_none=True),
                "target": {
                    "role": target.role if target else None,
                    "name": target.name if target else None,
                    "bbox": list(result.bbox) if result.bbox else None,
                    "scroll": result.scroll.model_dump() if result.scroll else None,
                },
                "instruction_text": text,
                "section": part,
                "start_ms": start,
                "end_ms": start + result.duration_ms,
                "timing": {"start_ms": start, "end_ms": start + result.duration_ms},
            }
            print(
                seq,
                part,
                result.ok,
                text,
                "->",
                page.url[:80],
                result.error.code if result.error else "",
            )
            steps.append(step | {"ok": result.ok})
            return step

        # 1. The public part, for real.
        await page.goto("https://trello.com/", wait_until="domcontentloaded")
        try:
            await page.wait_for_load_state("networkidle", timeout=10_000)
        except Exception:  # noqa: BLE001, S110 - a busy page is still usable
            pass
        consent = await clear_consent(page)
        await do(
            1,
            Action(type="click"),
            Target(role="link", name="Log in"),
            "Select Log in.",
            "On trello.com",
        )
        fields = page.locator(
            "input[type=password], input[type=email], input[name=username]"
        )
        try:  # the sign-in page is a single-page app that renders late (blank for seconds)
            await fields.first.wait_for(state="visible", timeout=15_000)
        except Exception:  # noqa: BLE001, S110 - recorded as wall=0 below
            pass
        wall = await fields.count()
        title = await page.title()

        # 2. The hand-over: the user signs in on their own device. Krama never types here.
        start = recorder.get_relative_ms(int(time.time() * 1000))
        await page.screenshot(path=str(out / "2.png"))
        shots[2] = str(out / "2.png")
        steps.append(
            {
                "id": str(uuid.uuid4()),
                "seq": 2,
                "action": {"type": "wait"},
                "target": {"role": None, "name": None, "bbox": None, "scroll": None},
                "instruction_text": "Sign in to your Trello account. From here on the screens are a sketch.",
                "section": "Sign in (you do this)",
                "performed_by": "human",
                "start_ms": start,
                "end_ms": start + 1500,
                "timing": {"start_ms": start, "end_ms": start + 1500},
                "ok": True,
            }
        )
        await page.wait_for_timeout(1500)

        # 3. The signed-in part, as sketch screens.
        await page.goto(f"{ORIGIN}/trello/{draft['screens'][0]['id']}")
        await page.wait_for_timeout(800)
        for n, s in enumerate(draft["steps"], 3):
            action, target = target_of(draft, s)
            await do(n, action, target, s["instruction"], "After signing in (sketch)")
        events = await recorder.stop()
        await browser.close()

    workflow = {
        "id": str(uuid.uuid4()),
        "title": "Create a board in Trello",
        "task": "Create a board in Trello",
        "viewport": {"width": 1280, "height": 800, "device_scale_factor": 1.0},
        "steps": [{k: v for k, v in s.items() if k != "ok"} for s in steps],
    }
    (out / "workflow.json").write_text(
        json.dumps(workflow, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out / "screenshots.json").write_text(
        json.dumps(shots, indent=2) + "\n", encoding="utf-8"
    )
    (out / "recording.json").write_text(json.dumps(events), encoding="utf-8")
    summary = {
        "consent_clicks": consent,
        "sign_in_wall_fields": wall,
        "sign_in_title": title,
        "steps": len(steps),
        "ok": sum(s["ok"] for s in steps),
        "rrweb_events": len(events),
        "seconds": round(time.perf_counter() - t0, 1),
        "llm_calls": 0,
    }
    save("hybrid-trello.json", summary)
    print(summary)


if __name__ == "__main__":
    asyncio.run(main())
