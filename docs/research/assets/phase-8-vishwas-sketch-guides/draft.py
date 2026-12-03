"""R2a: one LLM call turns an official guide into steps and sketch-screen descriptions (JSON, no HTML).

    uv run --project backend python docs/research/assets/phase-8-vishwas-sketch-guides/draft.py [task ...]

Reads pages/<task>.txt (fetch.py), asks Groq (the production `OpenAICompatProvider`, gpt-oss-120b first) for a
`GuideDraft`, then checks it by code:

- every step's `source_quote` must be in the page text (else the step is "ungrounded");
- `model_quote`, the page's words naming the device's model or software version, must be in the page text;
- confidence comes from code, not the LLM: official domain + a checked model quote = High; official domain
  without one = Medium; anything else = Low.

Writes results/draft-<task>.json.
"""

import asyncio
import re
import sys
import time
from pathlib import Path
from typing import Literal

from common import HERE, TASKS, env, is_official, load, save
from pydantic import BaseModel, ConfigDict, Field

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))

from app.llm.base import LLMError
from app.llm.openai_compat import GROQ_MODELS, GROQ_URL, OpenAICompatProvider
from app.llm.untrusted import UNTRUSTED_DATA_RULE, untrusted_block


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(
        description="The text shown on the item, exactly as the guide names it."
    )
    kind: Literal[
        "menu_item", "button", "toggle", "text_field", "tab", "list_item", "text"
    ]
    icon: str = Field(
        description="One plain word for an icon (wifi, gear, printer, plus), or empty."
    )
    detail: str = Field(description="Small second line under the label, or empty.")
    on: bool = Field(description="For a toggle: whether it is on before the step.")


class Screen(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="s1, s2, ...")
    title: str = Field(description="The heading at the top of this screen.")
    layout: Literal["list", "grid", "sidebar", "dialog", "form"]
    sidebar: list[str] = Field(
        description="For layout=sidebar: the left menu's labels, in order. Else empty."
    )
    items: list[Item] = Field(
        description="What the screen shows, top to bottom; 3 to 8 items."
    )


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")

    screen_id: str
    target: str = Field(
        description="The label of the item to use: exactly one item's label on that screen."
    )
    action: Literal["select", "toggle", "type"]
    value: str = Field(description="For action=type: an example value. Else empty.")
    instruction: str = Field(
        description="One short sentence telling the user what to do on their device."
    )
    source_quote: str = Field(
        description="The guide's own words for this step, copied exactly (3-15 words)."
    )
    risky: bool = Field(
        description="True if the step deletes data, resets, or can't be undone."
    )


class GuideDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    frame: Literal["tv", "phone", "desktop", "browser"]
    model_quote: str = Field(
        description="The guide's own words naming the device model, year or software version it covers, "
        "copied exactly. Empty if the guide names none."
    )
    screens: list[Screen] = Field(
        description="3 to 5 screens, in the order the user sees them."
    )
    steps: list[Step] = Field(
        description="One step per action, in order; every step's target is on its screen."
    )


SYSTEM = "\n".join(
    [
        "You turn a device maker's official help page into a short visual guide: the screens the user will",
        "see and one step per action. Krama draws each screen as a simple sketch, so describe only what the",
        "user needs: the screen's title and its main items, with the item to use among them.",
        "Rules:",
        "- Take every step and every label from the guide. Never invent a menu, a label or a step.",
        "- If the guide gives several ways, use the first full way for the given device.",
        "- One screen per page, menu or dialog the user sees, in order. The first screen is where the user",
        "  starts (the TV's home screen, the phone's home screen, the Start menu, the site's header).",
        '- A menu path like "Settings > Network > Wi-Fi" is one step per item, each on its own screen.',
        "- A step's target is the text the user sees on that item, exactly as the guide writes it; never a",
        '  description like "printer list" or "Set as default button". For the user\'s own things (their',
        '  printer, their network, their board) use a plausible example name, such as "Office printer".',
        "- action=type targets the field's label (Password, Board title), and value is an example.",
        '- Leave out optional steps ("if you want", "you can").',
        "- Add 2 to 5 plausible neighbouring items per screen so it looks like a real menu.",
        "- source_quote and model_quote must be copied character for character from the guide.",
        '  model_quote is how the guide names what it covers, for example "Windows 11", "Android 14 and up",',
        '  "2022 models" or a model number; empty if the guide names none.',
        UNTRUSTED_DATA_RULE,
    ]
)


def prompt(task: str, device: str, url: str, text: str) -> str:
    return "\n".join(
        [
            f"Task: {task}",
            f"Device: {device}",
            f"Guide URL: {url}",
            untrusted_block("guide", text[:6000]),
        ]
    )


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def check(draft: GuideDraft, text: str, url: str, official: str) -> dict[str, object]:
    page = _norm(text)
    screens = {s.id: s for s in draft.screens}
    steps = []
    for i, step in enumerate(draft.steps, 1):
        screen = screens.get(step.screen_id)
        labels = (
            [item.label for item in screen.items] + screen.sidebar if screen else []
        )
        steps.append(
            {
                "seq": i,
                "grounded": bool(_norm(step.source_quote))
                and _norm(step.source_quote) in page,
                "target_on_screen": step.target in labels,
                "target_in_guide": _norm(step.target) in page,
            }
        )
    model_checked = bool(_norm(draft.model_quote)) and _norm(draft.model_quote) in page
    if is_official(url, official) and model_checked:
        confidence = "high"
    elif is_official(url, official):
        confidence = "medium"
    else:
        confidence = "low"
    return {
        "confidence": confidence,
        "model_quote_checked": model_checked,
        "steps": steps,
        "grounded": sum(s["grounded"] for s in steps),
        "targets_ok": sum(s["target_on_screen"] for s in steps),
        "targets_in_guide": sum(s["target_in_guide"] for s in steps),
    }


async def main(tasks: list[str]) -> None:
    llm = OpenAICompatProvider(GROQ_URL, env("GROQ_API_KEY"), list(GROQ_MODELS))
    fetched = load("fetch.json")
    for n, name in enumerate(tasks):
        if n:
            await asyncio.sleep(
                30
            )  # Groq's free 8,000 tokens a minute: one draft is ~2.5k plus reasoning
        base = name.split("-")[0]
        t = TASKS[base]
        url = fetched[name]["url"]
        text = (HERE / "pages" / f"{name}.txt").read_text(encoding="utf-8")
        t0 = time.perf_counter()
        try:
            result = await llm.generate(
                system=SYSTEM,
                prompt=prompt(t["task"], t["device"], url, text),
                schema=GuideDraft,
            )
        except LLMError as e:
            failed = [
                (a.model, a.status, a.http_code, (a.message or "")[:200])
                for a in e.attempts
            ]
            save(
                f"draft-{name}-failed.json",
                {"task": name, "error": str(e), "attempts": failed},
            )
            print(name, "FAILED", failed)
            continue
        seconds = round(time.perf_counter() - t0, 1)
        checks = check(result.value, text, url, t["official"])
        save(
            f"draft-{name}.json",
            {
                "task": name,
                "url": url,
                "model": result.model,
                "seconds": seconds,
                "attempts": [a.model_dump() for a in result.attempts],
                "checks": checks,
                "draft": result.value.model_dump(),
            },
        )
        print(
            name, result.model, f"{seconds}s", checks["confidence"],
            f"grounded {checks['grounded']}/{len(result.value.steps)}",
            f"targets {checks['targets_ok']}/{len(result.value.steps)}",
            [(a.status, a.tokens_in, a.tokens_out) for a in result.attempts],
        )  # fmt: skip


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["windows", "android", "tv", "tv-2022", "trello"]))
