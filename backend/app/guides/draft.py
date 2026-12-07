"""One LLM call turns an official help page into a `GuideDraft`; code checks and repairs it (ADR 0015 §3-4).

The draft describes screens as data (no HTML) and one step per action, each quoting the page. Then, by code:

- repair: a label in both a screen's sidebar and its list stays in the sidebar; a repeated label on one
  screen is dropped; a step filed under the wrong screen moves to the first later screen that has its target;
- check: every step's quote is on the page, its target is on its screen, and its action fits the item (type
  into a field, toggle a switch, select anything else);
- a draft that still has problems gets ONE more call with the problems listed; after that, no sketch;
- the confidence level comes from code, never from the LLM (the spike's LLM claims about which model a page
  covers were wrong twice).
"""

import json
import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.contracts_gen.guide_schema import GuideRequest
from app.guides.reader import PageText
from app.guides.search import device_of
from app.llm.base import LLMAttempt, LLMError, LLMProvider
from app.llm.untrusted import UNTRUSTED_DATA_RULE, untrusted_block

PAGE_CHARS = 6_000
"""How much of the page the LLM sees: one draft is ~2.5k tokens plus reasoning, within Groq's 8k a minute."""
MAX_SCREENS = 8
MAX_STEPS = 12

type ItemKind = Literal["menu_item", "button", "toggle", "text_field", "tab", "list_item", "text"]


class DraftItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(description="The text shown on the item, exactly as the guide names it.")
    kind: ItemKind
    icon: str = Field(default="", description="One plain word for an icon (wifi, gear, printer), or empty.")
    detail: str = Field(default="", description="Small second line under the label, or empty.")
    on: bool = Field(default=False, description="For a toggle: whether it is on before the step.")


class DraftScreen(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="s1, s2, ...")
    title: str = Field(description="The heading at the top of this screen.")
    layout: Literal["list", "grid", "sidebar", "dialog", "form"]
    sidebar: list[str] = Field(
        default_factory=list, description="For layout=sidebar: the left menu's labels, in order. Else empty."
    )
    items: list[DraftItem] = Field(description="What the screen shows, top to bottom; 3 to 8 items.")


class DraftStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    screen_id: str
    target: str = Field(description="The label of the item to use: exactly one item's label on that screen.")
    action: Literal["select", "toggle", "type"]
    value: str = Field(default="", description="For action=type: an example value. Else empty.")
    instruction: str = Field(description="One short sentence telling the user what to do on their device.")
    source_quote: str = Field(description="The guide's own words for this step, copied exactly (3-15 words).")
    risky: bool = Field(default=False, description="True if it deletes data, resets or can't be undone.")


class GuideDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    model_quote: str = Field(
        description="The guide's own words naming the device model, year or software version it covers, "
        "copied exactly. Empty if the guide names none."
    )
    screens: list[DraftScreen] = Field(description="3 to 5 screens, in the order the user sees them.")
    steps: list[DraftStep] = Field(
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
        "- action=toggle targets a toggle item; action=select targets any other item.",
        '- Leave out optional steps ("if you want", "you can").',
        "- Use the device's own verb in each instruction: click on a computer or website, tap on a phone,",
        "  select with the remote on a TV.",
        "- Add 2 to 5 plausible neighbouring items per screen so it looks like a real menu.",
        "- source_quote and model_quote must be copied character for character from the guide.",
        '  model_quote is how the guide names what it covers, for example "Windows 11", "Android 14 and up",',
        '  "2022 models" or a model number; empty if the guide names none.',
        UNTRUSTED_DATA_RULE,
    ]
)

FIX = (
    "Your previous draft is below, with the problems a check found. Write the whole draft again with them "
    "fixed: every step's target must be the label of an item on that step's screen, and every source_quote "
    "must be copied exactly from the guide. If the user starts by opening an app or menu that is not drawn "
    "yet, add that starting screen first."
)


@dataclass
class Drafted:
    """What the drafting produced. `draft` is None when no call gave a usable reply."""

    draft: GuideDraft | None
    problems: list[str]
    calls: int
    attempts: list[LLMAttempt] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.draft is not None and not self.problems


def prompt(request: GuideRequest, page: PageText) -> str:
    return "\n".join(
        [
            f"Task: {request.task}",
            f"Device: {device_of(request)}",
            f"Guide URL: {page.url}",
            untrusted_block("guide", page.text[:PAGE_CHARS]),
        ]
    )


async def draft_guide(llm: LLMProvider, request: GuideRequest, page: PageText) -> Drafted:
    """The draft, repaired and checked; re-asked once if it still has problems. Raises `LLMError` only when
    the first call fails (a failed re-ask keeps the first draft and its problems)."""
    first = await llm.generate(system=SYSTEM, prompt=prompt(request, page), schema=GuideDraft)
    draft = repair(first.value)
    problems = check(draft, page.text)
    attempts = list(first.attempts)
    if not problems:
        return Drafted(draft, [], 1, attempts)
    ask = "\n\n".join(
        [
            prompt(request, page),
            FIX,
            "Problems:\n" + "\n".join(f"- {p}" for p in problems),
            "Previous draft:\n" + json.dumps(first.value.model_dump(), ensure_ascii=False),
        ]
    )
    try:
        second = await llm.generate(system=SYSTEM, prompt=ask, schema=GuideDraft)
    except LLMError as e:
        return Drafted(draft, problems, 2, attempts + list(e.attempts))
    draft = repair(second.value)
    return Drafted(draft, check(draft, page.text), 2, attempts + list(second.attempts))


def norm(text: str) -> str:
    """Lower case, letters and digits only, single spaces: how quotes are compared with the page."""
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def labels(screen: DraftScreen) -> list[str]:
    return [*screen.sidebar, *(i.label for i in screen.items)]


def repair(draft: GuideDraft) -> GuideDraft:
    """A copy with the mistakes code can fix fixed (see the module doc). Unfixable ones are left for
    `check` to report."""
    draft = draft.model_copy(deep=True)
    for screen in draft.screens:
        side = set(screen.sidebar)
        seen: set[str] = set()
        items = []
        for item in screen.items:
            if item.label in side or item.label in seen or not item.label.strip():
                continue
            seen.add(item.label)
            items.append(item)
        screen.items = items
        screen.sidebar = list(dict.fromkeys(s for s in screen.sidebar if s.strip()))
    order = [s.id for s in draft.screens]
    previous = 0
    for step in draft.steps:
        own = order.index(step.screen_id) if step.screen_id in order else previous
        candidates = [own] + [i for i in range(previous, len(order)) if i != own]
        found = next((i for i in candidates if step.target in labels(draft.screens[i])), None)
        if found is None:
            continue
        step.screen_id = order[found]
        previous = found
    _toggle_start_states(draft)
    return draft


_VERB = r"\b(turn|switch|toggle|slide)\w* (it |this |the \w+ )?"
_TURN_OFF = re.compile(_VERB + r"off\b|\bdisabl|\bdeactivat", re.I)
_TURN_ON = re.compile(_VERB + r"on\b|\benabl|\bactivat", re.I)


def _toggle_start_states(draft: GuideDraft) -> None:
    """A toggle's state before its first step, from that step's words: "Turn off X" means X is on. The
    LLM's `on` is a guess (the spike's Windows draft drew the switch off, so "Turn off" turned it on)."""
    done: set[tuple[str, str]] = set()
    for step in draft.steps:
        key = (step.screen_id, step.target)
        if step.action != "toggle" or key in done:
            continue
        done.add(key)
        item = item_of(draft, step)
        if item is None or item.kind != "toggle":
            continue
        for words in (step.instruction, step.source_quote):  # what the user reads decides, else the guide
            if _TURN_OFF.search(words):
                item.on = True
                break
            if _TURN_ON.search(words):
                item.on = False
                break


def item_of(draft: GuideDraft, step: DraftStep) -> DraftItem | None:
    """The item a step uses; a sidebar entry is a menu item."""
    screen = next((s for s in draft.screens if s.id == step.screen_id), None)
    if screen is None:
        return None
    item = next((i for i in screen.items if i.label == step.target), None)
    if item is None and step.target in screen.sidebar:
        return DraftItem(label=step.target, kind="menu_item")
    return item


def check(draft: GuideDraft, page_text: str) -> list[str]:
    """What still keeps the draft from being drawn and followed, in words for the re-ask. Empty: usable."""
    problems: list[str] = []
    if not draft.steps:
        problems.append("the draft has no steps")
    if not draft.screens:
        problems.append("the draft has no screens")
    if len(draft.steps) > MAX_STEPS:
        problems.append(f"the draft has {len(draft.steps)} steps; use at most {MAX_STEPS}")
    if len(draft.screens) > MAX_SCREENS:
        problems.append(f"the draft has {len(draft.screens)} screens; use at most {MAX_SCREENS}")
    if len({s.id for s in draft.screens}) != len(draft.screens):
        problems.append("two screens have the same id")
    page = norm(page_text)
    for n, step in enumerate(draft.steps, 1):
        item = item_of(draft, step)
        if item is None:
            problems.append(f"step {n}: {step.target!r} is on no screen")
            continue
        quote = norm(step.source_quote)
        if not quote or quote not in page:
            problems.append(f"step {n}: its source_quote is not in the guide")
        if step.action == "type" and item.kind != "text_field":
            problems.append(f"step {n}: type needs a text_field, but {step.target!r} is a {item.kind}")
        elif step.action == "toggle" and item.kind != "toggle":
            problems.append(f"step {n}: toggle needs a toggle, but {step.target!r} is a {item.kind}")
        elif step.action == "select" and item.kind in ("toggle", "text_field", "text"):
            problems.append(f"step {n}: select can't use {step.target!r}, a {item.kind}")
        if not step.instruction.strip():
            problems.append(f"step {n}: it has no instruction")
        before = draft.steps[n - 2] if n > 1 else None
        if before is not None and before.action == "type" and before.screen_id != step.screen_id:
            # Typing never opens a screen: the sketch would stay on the form (#534, Windows background).
            problems.append(
                f"step {n}: it is on another screen, but step {n - 1} only types; "
                "add the step that opens it (e.g. select Open or Save) on the same screen as the typing"
            )
    return problems


def confidence(
    request: GuideRequest, draft: GuideDraft, page_text: str, *, official: bool
) -> Literal["high", "medium"] | None:
    """ADR 0015 §4, by code. High: an official page that names the user's model, year or version (its
    quote is on the page and has the model or version the user gave), or a web app's own help.
    Medium: official without that. None (low): not official; no sketch."""
    if not official:
        return None
    if request.device_kind == "website":
        return "high"
    quote = norm(draft.model_quote)
    if not quote or quote not in norm(page_text):
        return "medium"
    given = norm(" ".join(p for p in (request.model, request.version) if p))
    if not given:
        return "high"
    # Numbers decide when the user gave any (Windows 10 is not Windows 11); else the words do.
    words = set(given.split()) - set(norm(request.brand).split())
    numbered = {w for w in words if any(c.isdigit() for c in w)}
    return "high" if (numbered or words) & set(quote.split()) else "medium"
