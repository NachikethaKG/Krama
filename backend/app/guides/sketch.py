"""Draw a draft's screens as sketch pages, by code, and turn its steps into a plan (ADR 0015 §5-6).

The pages are served on the reserved origin `https://sketch.krama.invalid` by Playwright route interception
(`serve`), so nothing reaches the network. A screen is drawn for the steps done so far, which the URL carries
(`/s2?step=3`): a toggle shows its new state, and the controls of the next steps are live.

- Every label comes from a help page: it is escaped, and the page has no script.
- Each item is a real control named by its label (button, switch, textbox, tab), so the step executor finds it
  by exact role and name, as on a real site.
- A select or toggle is a button in a form whose action is the next step's screen: a click is a navigation,
  so `url_matches` proves the step happened. A type is a fill, proved by `field_values`.
- Every frame says it is a sketch.
"""

from dataclasses import dataclass
from functools import cache
from html import escape
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

from app.contracts_gen.common_schema import Action, ElementRef, ExpectedState, FieldValue, Target
from app.contracts_gen.guide_schema import DeviceKind
from app.contracts_gen.plan_schema import PlannedStep
from app.guides.draft import DraftItem, DraftScreen, GuideDraft, item_of

ORIGIN = "https://sketch.krama.invalid"
# The handwriting font (Patrick Hand, SIL OFL 1.1: fonts/OFL.txt), served on the sketch origin so the screens
# look the same on every machine. Nothing is fetched from the internet.
FONT_PATH = "/_font/patrick-hand.ttf"
FONT_FILE = Path(__file__).parent / "fonts" / "PatrickHand-Regular.ttf"
VIEWPORT = {"width": 1280, "height": 800}
NOTE = "Sketch · your screen should look roughly like this"

type Frame = Literal["tv", "phone", "desktop", "browser"]
FRAMES: dict[str, Frame] = {"tv": "tv", "phone": "phone", "computer": "desktop", "website": "browser"}
ROLES = {"toggle": "switch", "text_field": "textbox", "tab": "tab"}


def frame_of(device_kind: DeviceKind) -> Frame:
    """The device type comes from the user's request, never from the LLM (the spike's qwen drew a TV as a
    window)."""
    return FRAMES[device_kind]


def normalize(draft: GuideDraft) -> GuideDraft:
    """Screen ids become s1, s2, ... (they end up in URLs), and screens no step uses after the last used one
    are dropped."""
    draft = draft.model_copy(deep=True)
    ids = {s.id: f"s{n}" for n, s in enumerate(draft.screens, 1)}
    for screen in draft.screens:
        screen.id = ids[screen.id]
    for step in draft.steps:
        step.screen_id = ids.get(step.screen_id, step.screen_id)
    used = [n for n, s in enumerate(draft.screens) if any(st.screen_id == s.id for st in draft.steps)]
    if used:
        draft.screens = draft.screens[: max(used) + 1]
    return draft


def role_of(item: DraftItem) -> str:
    return ROLES.get(item.kind, "button")


def destination(draft: GuideDraft, seq: int) -> str:
    """Where step `seq` (1-based, a select or toggle) leads: the next step's screen, or its own screen if it
    is the last step."""
    steps = draft.steps
    after = steps[seq] if seq < len(steps) else steps[seq - 1]
    return after.screen_id


def plan_steps(draft: GuideDraft) -> list[PlannedStep]:
    """The draft's steps as an approved plan: what the run executes and checks, with no LLM call."""
    out: list[PlannedStep] = []
    for seq, step in enumerate(draft.steps, 1):
        item = item_of(draft, step)
        assert item is not None, "check() rejects a step whose target is on no screen"
        role = role_of(item)
        if step.action == "type":
            value = step.value or "Example"
            action = Action(type="fill", value=value)
            expected = ExpectedState(field_values=[FieldValue(role=role, name=step.target, value=value)])
        else:
            action = Action(type="click")
            to = destination(draft, seq)
            expected = ExpectedState(url_matches=f"^/{to}\\?step={seq}$")
            on = toggled_on(draft, step.screen_id, step.target, seq)
            if step.action == "toggle" and to == step.screen_id and on:
                expected.checked = [ElementRef(role=role, name=step.target)]
        out.append(
            PlannedStep(
                seq=seq,
                action=action,
                target=Target(role=role, name=step.target),
                instruction_text=step.instruction.strip(),
                expected_state=expected,
                risk="high" if step.risky else "low",
            )
        )
    return out


def toggled_on(draft: GuideDraft, screen_id: str, label: str, done: int) -> bool:
    """A toggle's state after the first `done` steps: as drawn, flipped by each toggle step on it."""
    screen = next(s for s in draft.screens if s.id == screen_id)
    item = next((i for i in screen.items if i.label == label), None)
    on = bool(item and item.on)
    for step in draft.steps[:done]:
        if step.action == "toggle" and step.screen_id == screen_id and step.target == label:
            on = not on
    return on


def live_steps(draft: GuideDraft, screen_id: str, done: int) -> dict[str, int]:
    """The controls that are live on this screen after `done` steps: the next steps on it, up to and
    including the first select or toggle (types before it fill fields on the same screen). Label -> seq."""
    live: dict[str, int] = {}
    for seq in range(done + 1, len(draft.steps) + 1):
        step = draft.steps[seq - 1]
        if step.screen_id != screen_id:
            break
        live.setdefault(step.target, seq)
        if step.action != "type":
            break
    return live


@dataclass(frozen=True)
class Sketch:
    """A drawn guide: its screens for `serve`, its start path and its plan."""

    draft: GuideDraft
    frame: Frame
    site: str
    """For a website guide, the host shown in the drawn address bar (the web app's own)."""

    @property
    def start_path(self) -> str:
        return f"/{self.draft.screens[0].id}"

    def page(self, path: str, query: str = "") -> str | None:
        """The HTML for a URL path and query on the sketch origin, or None (not one of its screens)."""
        screen_id = path.strip("/")
        screen = next((s for s in self.draft.screens if s.id == screen_id), None)
        if screen is None:
            return None
        raw = parse_qs(query).get("step", ["0"])[0]
        done = int(raw) if raw.isdigit() and int(raw) <= len(self.draft.steps) else 0
        return screen_html(self, screen, done)

    def pages(self) -> dict[str, str]:
        """Each screen as first drawn, by path: kept with the guide for review."""
        return {f"/{s.id}": screen_html(self, s, 0) for s in self.draft.screens}


def sketch_of(draft: GuideDraft, device_kind: DeviceKind, site: str = "") -> Sketch:
    return Sketch(draft=normalize(draft), frame=frame_of(device_kind), site=site)


def is_sketch_url(url: str) -> bool:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" == ORIGIN


async def serve(sketch: Sketch, route: Any) -> None:
    """A Playwright route handler for the whole context: the sketch's pages, and nothing else (every other
    request, to any host, is aborted)."""
    url = route.request.url
    if not is_sketch_url(url):
        await route.abort()
        return
    parts = urlsplit(url)
    if parts.path == FONT_PATH:
        await route.fulfill(status=200, content_type="font/ttf", body=_font())
        return
    html = sketch.page(parts.path, parts.query)
    if html is None:
        await route.fulfill(status=404, content_type="text/plain", body="Not a sketch screen")
        return
    await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)


@cache
def _font() -> bytes:
    return FONT_FILE.read_bytes()


# Hand-drawn look: wobbly corners (two radii per corner), dark pen lines and the bundled handwriting
# font (#532), with system ones as a fallback.
CSS = """
@font-face { font-family: "Krama Hand"; src: url("/_font/patrick-hand.ttf") format("truetype");
  font-display: block; }
* { box-sizing: border-box; }
body { margin: 0; width: 1280px; height: 800px; background: #fdfdfb; color: #222;
  font-family: "Krama Hand", "Segoe Print", "Comic Sans MS", "Chalkboard SE", cursive; overflow: hidden; }
.note { position: absolute; top: 14px; right: 22px; font-size: 15px; color: #8a6d1d; background: #fff6d6;
  border: 1.5px dashed #c9a43a; padding: 4px 10px; border-radius: 8px; transform: rotate(1deg); }
.wobble { border: 2.5px solid #2b2b2b; border-radius: 255px 12px 225px 12px / 12px 225px 12px 255px; }
.frame { position: absolute; background: #fff; overflow: hidden; }
.tv { left: 110px; top: 70px; width: 1060px; height: 600px; border-width: 10px; }
.tv-stand { position: absolute; left: 590px; top: 690px; width: 100px; height: 40px; border-top: none; }
.phone { left: 455px; top: 40px; width: 370px; height: 720px; border-width: 6px; border-radius: 38px; }
.phone .bar { height: 26px; display: flex; justify-content: space-between; padding: 4px 18px;
  font-size: 13px; color: #555; }
.desktop, .browser { left: 70px; top: 60px; width: 1140px; height: 690px; }
.titlebar { height: 38px; border-bottom: 2px solid #2b2b2b; display: flex; align-items: center; gap: 8px;
  padding: 0 14px; font-size: 15px; }
.dot { width: 12px; height: 12px; border: 2px solid #2b2b2b; border-radius: 50%; }
.urlbar { flex: 1; margin-left: 12px; height: 24px; border: 2px solid #2b2b2b; border-radius: 12px;
  padding: 0 10px; font-size: 13px; color: #777; line-height: 20px; }
.content { padding: 22px 28px; height: calc(100% - 38px); position: relative; }
.phone .content { padding: 14px 16px; height: calc(100% - 26px); }
.tv .content { padding: 34px 48px; height: 100%; }
h1 { margin: 0 0 18px; font-size: 30px; font-weight: 700; }
.phone h1 { font-size: 26px; }
.items { display: flex; flex-direction: column; gap: 10px; }
.grid .items { flex-direction: row; flex-wrap: wrap; gap: 16px; }
.grid .item { width: 200px; height: 120px; flex-direction: column; justify-content: center; }
form { display: contents; }
.item { all: unset; display: flex; align-items: center; gap: 14px; padding: 10px 16px; min-height: 52px;
  font: inherit; font-size: 20px; cursor: pointer; background: #fff; }
.tv .item { font-size: 24px; min-height: 60px; }
.item.wobble { border: 2.5px solid #2b2b2b; border-radius: 255px 12px 225px 12px / 12px 225px 12px 255px; }
.item .sub { display: block; font-size: 14px; color: #777; }
.item.text { border-style: dashed; color: #555; cursor: default; }
.icon { width: 34px; height: 34px; flex: none; }
.row { display: flex; align-items: center; gap: 14px; padding: 10px 16px; min-height: 52px; font-size: 20px; }
.toggle { all: unset; margin-left: auto; width: 54px; height: 28px; border: 2.5px solid #2b2b2b;
  border-radius: 16px; position: relative; cursor: pointer; flex: none; }
.toggle::after { content: ""; position: absolute; top: 3px; left: 4px; width: 17px; height: 17px;
  border-radius: 50%; background: #2b2b2b; }
.toggle[aria-checked=true] { background: #d7e6ff; } .toggle[aria-checked=true]::after { left: 27px; }
.field { display: flex; flex-direction: column; gap: 6px; font-size: 18px; }
.field input { font: inherit; font-size: 20px; padding: 10px 14px; background: #fff; }
.tabs { display: flex; gap: 10px; margin-bottom: 16px; }
.tab { all: unset; font: inherit; font-size: 19px; padding: 6px 18px; cursor: pointer; }
.tab.wobble { border: 2.5px solid #2b2b2b; border-radius: 255px 12px 225px 12px / 12px 225px 12px 255px; }
.sidebar-layout { display: flex; gap: 26px; height: calc(100% - 60px); }
.side { width: 270px; display: flex; flex-direction: column; gap: 6px; padding-right: 18px;
  border-right: 2px dashed #999; }
.side .item { border: none; min-height: 42px; font-size: 18px; }
.main { flex: 1; }
.dim { position: absolute; inset: 0; background: rgba(40,40,40,.18); }
.dialog { position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%) rotate(-.4deg);
  min-width: 440px; max-width: 70%; padding: 22px 26px; background: #fff; }
.dialog .items { gap: 12px; }
"""

ICONS = {
    "wifi": '<path d="M4 13a14 14 0 0 1 26 0M8 18a9 9 0 0 1 18 0M12.5 23a4 4 0 0 1 9 0"/>'
    '<circle cx="17" cy="28" r="2"/>',
    "gear": '<circle cx="17" cy="17" r="5"/>'
    '<path d="M17 3v5M17 26v5M3 17h5M26 17h5M7 7l4 4M23 23l4 4M27 7l-4 4M11 23l-4 4"/>',
    "printer": '<rect x="6" y="13" width="22" height="11" rx="2"/><path d="M10 13V5h14v8M10 21h14v8H10z"/>',
    "plus": '<path d="M17 6v22M6 17h22"/>',
    "bluetooth": '<path d="M10 11l14 12-7 6V5l7 6-14 12"/>',
    "network": '<circle cx="17" cy="17" r="12"/><path d="M5 17h24M17 5c-6 7-6 17 0 24M17 5c6 7 6 17 0 24"/>',
    "lock": '<rect x="8" y="15" width="18" height="14" rx="2"/><path d="M12 15v-4a5 5 0 0 1 10 0v4"/>',
    "battery": '<rect x="5" y="11" width="22" height="12" rx="2"/><path d="M29 15v4"/>',
    "apps": '<rect x="6" y="6" width="9" height="9"/><rect x="19" y="6" width="9" height="9"/>'
    '<rect x="6" y="19" width="9" height="9"/><rect x="19" y="19" width="9" height="9"/>',
    "picture": '<rect x="5" y="7" width="24" height="20" rx="2"/><path d="M5 23l7-7 6 6 4-4 7 7"/>',
    "sound": '<path d="M6 13h5l7-6v20l-7-6H6zM23 12a7 7 0 0 1 0 10"/>',
    "home": '<path d="M5 17L17 6l12 11M9 14v14h16V14"/>',
    "search": '<circle cx="14" cy="14" r="8"/><path d="M20 20l8 8"/>',
    "person": '<circle cx="17" cy="11" r="5"/><path d="M7 29a10 10 0 0 1 20 0"/>',
    "board": '<rect x="5" y="6" width="24" height="22" rx="2"/><path d="M12 6v22M19 6v22"/>',
}
ALIASES = {
    "settings": "gear",
    "internet": "network",
    "ethernet": "network",
    "hotspot": "wifi",
    "security": "lock",
    "display": "picture",
    "audio": "sound",
    "account": "person",
    "devices": "bluetooth",
}


def icon(word: str) -> str:
    key = word.lower().strip()
    body = ICONS.get(ALIASES.get(key, key))
    if body is None:
        return ""
    return (
        '<svg class="icon" viewBox="0 0 34 34" fill="none" stroke="#2b2b2b" stroke-width="2.2" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{body}</svg>'
    )


def _form(sketch: Sketch, seq: int | None, control: str) -> str:
    """`control` in a form that goes to step `seq`'s destination; just the control if it isn't live."""
    if seq is None:
        return control
    to = destination(sketch.draft, seq)
    hidden = f'<input type="hidden" name="step" value="{seq}">'
    return f'<form action="/{to}" method="get">{hidden}{control}</form>'


def _item_html(sketch: Sketch, screen: DraftScreen, item: DraftItem, done: int, live: dict[str, int]) -> str:
    label = escape(item.label)
    seq = live.get(item.label)
    shown = item.detail and item.detail != item.label
    sub = f'<span class="sub">{escape(item.detail)}</span>' if shown else ""
    text = f"<span>{label}{sub}</span>"
    if item.kind == "toggle":
        state = "true" if toggled_on(sketch.draft, screen.id, item.label, done) else "false"
        switch = f'<button class="toggle" role="switch" aria-checked="{state}" aria-label="{label}"></button>'
        return f'<div class="row wobble">{icon(item.icon)}{text}{_form(sketch, seq, switch)}</div>'
    if item.kind == "text_field":
        return f'<label class="field">{label}<input class="wobble" aria-label="{label}" value=""></label>'
    if item.kind == "text":
        return f'<div class="item wobble text">{text}</div>'
    if item.kind == "tab":
        return _form(sketch, seq, f'<button class="tab wobble" role="tab">{label}</button>')
    return _form(sketch, seq, f'<button class="item wobble">{icon(item.icon)}{text}</button>')


def screen_html(sketch: Sketch, screen: DraftScreen, done: int) -> str:
    live = live_steps(sketch.draft, screen.id, done)

    def html(item: DraftItem) -> str:
        return _item_html(sketch, screen, item, done, live)

    tabs = [i for i in screen.items if i.kind == "tab"]
    rest = [i for i in screen.items if i.kind != "tab"]
    tab_row = f'<div class="tabs" role="tablist">{"".join(html(t) for t in tabs)}</div>' if tabs else ""
    items = f'<div class="items">{"".join(html(i) for i in rest)}</div>'
    title = f"<h1>{escape(screen.title)}</h1>"
    if screen.layout == "sidebar" and screen.sidebar:
        side = "".join(html(DraftItem(label=s, kind="menu_item")) for s in screen.sidebar)
        body = (
            f'{title}<div class="sidebar-layout"><nav class="side">{side}</nav>'
            f'<div class="main">{tab_row}{items}</div></div>'
        )
    elif screen.layout == "dialog":
        body = (
            '<div class="dim"></div>'
            f'<div class="dialog wobble" role="dialog" aria-label="{escape(screen.title)}">'
            f"{title}{tab_row}{items}</div>"
        )
    else:
        body = f'<div class="{screen.layout}">{title}{tab_row}{items}</div>'
    chrome = ""
    if sketch.frame == "phone":
        chrome = '<div class="bar"><span>9:41</span><span>▂▄▆ ◔</span></div>'
    elif sketch.frame == "desktop":
        chrome = f'<div class="titlebar"><span>{escape(screen.title)}</span></div>'
    elif sketch.frame == "browser":
        chrome = (
            '<div class="titlebar">'
            '<span class="dot"></span><span class="dot"></span><span class="dot"></span>'
            f'<span class="urlbar">{escape(sketch.site)}</span></div>'
        )
    stand = '<div class="tv-stand wobble"></div>' if sketch.frame == "tv" else ""
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{escape(screen.title)} (sketch)</title><style>{CSS}</style></head><body>"
        f'<div class="note" aria-hidden="true">{NOTE}</div>'
        f'<main class="frame wobble {sketch.frame}">{chrome}<div class="content">{body}</div></main>{stand}'
        "</body></html>\n"
    )
