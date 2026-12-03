"""Check and repair a draft by code, before any screen is drawn (R2/R3 finding).

The LLM sometimes files a step under the screen before or after the one its target is on, repeats a label in
a screen's sidebar and its list, or names a target that is on no screen. Rules, in order:

1. a label in both the sidebar and the list of one screen stays in the sidebar only;
2. each step's target is looked up on its own screen, then on the screens after the previous step's screen;
   the step moves to the first screen that has it;
3. a target that is on no screen is a problem: the guide can't be drawn followably. The caller asks the LLM
   once more with the problems listed, then refuses.
"""

from itertools import pairwise
from typing import Any


def labels(screen: dict[str, Any]) -> list[str]:
    return list(screen.get("sidebar") or []) + [i["label"] for i in screen["items"]]


def repair(draft: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    screens = draft["screens"]
    order = [s["id"] for s in screens]
    for screen in screens:
        side = set(screen.get("sidebar") or [])
        screen["items"] = [i for i in screen["items"] if i["label"] not in side]
    problems: list[str] = []
    moved = 0
    previous = 0
    for n, step in enumerate(draft["steps"], 1):
        own = order.index(step["screen_id"]) if step["screen_id"] in order else previous
        candidates = [own] + [i for i in range(previous, len(order)) if i != own]
        found = next(
            (i for i in candidates if step["target"] in labels(screens[i])), None
        )
        if found is None:
            problems.append(f"step {n}: {step['target']!r} is on no screen")
            continue
        if order[found] != step["screen_id"]:
            step["screen_id"] = order[found]
            moved += 1
        previous = found
    draft["repaired_moves"] = moved
    return draft, problems


def links(task: str, draft: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Per screen, the targets that open another screen: {screen_id: {label: path of the next screen}}.

    A step's target leads to the screen of the next step when that is another screen. A step that stays on
    its screen (type a password, then Done) leads nowhere, and neither does the last step."""
    out: dict[str, dict[str, str]] = {}
    steps = draft["steps"]
    for step, after in pairwise(steps):
        if step["action"] == "select" and after["screen_id"] != step["screen_id"]:
            out.setdefault(step["screen_id"], {})[step["target"]] = (
                f"/{task}/{after['screen_id']}"
            )
    return out
