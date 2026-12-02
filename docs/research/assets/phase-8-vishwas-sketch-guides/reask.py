"""R2d: a draft with problems after the code repair gets one more LLM call, with the problems listed.

    uv run --project backend python docs/research/assets/phase-8-vishwas-sketch-guides/reask.py [task ...]

For each task whose repaired draft (repair.py) still has a target on no screen, sends the same prompt plus the
first draft and its problems, then repairs and checks the answer again. The first draft is kept as
results/draft-<task>-first.json; the new one replaces results/draft-<task>.json, with `calls: 2`.
"""

import asyncio
import copy
import json
import sys
import time

from common import HERE, TASKS, env, load, save
from draft import SYSTEM, GuideDraft, check, prompt
from repair import repair

FIX = (
    "Your previous draft is below, with the problems a check found. Write the whole draft again with them "
    "fixed: every step's target must be the label of an item on that step's screen. If the user starts by "
    "opening an app or menu that is not drawn yet, add that starting screen first."
)


async def main(tasks: list[str]) -> None:
    from app.llm.openai_compat import (
        GROQ_MODELS,
        GROQ_URL,
        OpenAICompatProvider,
    )  # path set by draft.py

    llm = OpenAICompatProvider(GROQ_URL, env("GROQ_API_KEY"), list(GROQ_MODELS))
    fetched = load("fetch.json")
    for task in tasks:
        first = load(f"draft-{task}.json")
        _, problems = repair(copy.deepcopy(first["draft"]))
        if not problems:
            print(task, "no problems; skipped")
            continue
        t = TASKS[task.split("-")[0]]
        url = fetched[task]["url"]
        text = (HERE / "pages" / f"{task}.txt").read_text(encoding="utf-8")
        ask = "\n\n".join(
            [
                prompt(t["task"], t["device"], url, text),
                FIX,
                "Problems:\n" + "\n".join(f"- {p}" for p in problems),
                "Previous draft:\n" + json.dumps(first["draft"], ensure_ascii=False),
            ]
        )
        t0 = time.perf_counter()
        result = await llm.generate(system=SYSTEM, prompt=ask, schema=GuideDraft)
        seconds = round(time.perf_counter() - t0, 1)
        _, after = repair(copy.deepcopy(result.value.model_dump()))
        save(f"draft-{task}-first.json", first)
        save(
            f"draft-{task}.json",
            {
                "task": task,
                "url": url,
                "model": result.model,
                "seconds": round(first["seconds"] + seconds, 1),
                "calls": 2,
                "first_problems": problems,
                "problems_after": after,
                "attempts": first["attempts"]
                + [a.model_dump() for a in result.attempts],
                "checks": check(result.value, text, url, t["official"]),
                "draft": result.value.model_dump(),
            },
        )
        print(
            task,
            result.model,
            f"{seconds}s",
            "problems before",
            problems,
            "after",
            after,
        )
        await asyncio.sleep(30)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["windows", "tv", "tv-2022"]))
