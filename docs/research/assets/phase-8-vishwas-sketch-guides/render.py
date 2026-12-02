"""R2b: draw a draft's screens as sketch-style HTML pages, by code (no LLM), and screenshot them.

    uv run --project backend python docs/research/assets/phase-8-vishwas-sketch-guides/render.py [task ...]

Reads results/draft-<task>.json and writes screens/<task>/<screen>.html plus a PNG of each (1280x800, the
agent's viewport). The target of each step is drawn like any other item: the tutorial's highlight shows it.

Every label comes from a help page, so it is escaped; the page has no script. Each item is a real control with
its label as accessible name (button, switch, textbox, tab), so a click by role and name finds it, just as the
agent and the recorder find elements on a real site.
"""

import asyncio
import sys
from html import escape
from typing import Any

from common import HERE, load, save
from repair import links, repair

SCREENS = HERE / "screens"
FRAMES = {"tv": "tv", "android": "phone", "windows": "desktop", "trello": "browser"}

# Hand-drawn look: wobbly corners (two radii per corner), dark pen lines, a handwriting font where the system has
# one. Product code would bundle one OFL font so Linux containers draw the same.
CSS = """
* { box-sizing: border-box; }
body { margin: 0; width: 1280px; height: 800px; background: #fdfdfb; color: #222;
  font-family: "Segoe Print", "Comic Sans MS", "Chalkboard SE", "Patrick Hand", cursive; overflow: hidden; }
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
.item { all: unset; display: flex; align-items: center; gap: 14px; padding: 10px 16px; min-height: 52px;
  font: inherit; font-size: 20px; cursor: pointer; background: #fff; }
.tv .item { font-size: 24px; min-height: 60px; }
.item.wobble { border: 2.5px solid #2b2b2b; border-radius: 255px 12px 225px 12px / 12px 225px 12px 255px; }
.item .sub { display: block; font-size: 14px; color: #777; }
.item.text { border-style: dashed; color: #555; cursor: default; }
.icon { width: 34px; height: 34px; flex: none; }
.switch { margin-left: auto; width: 54px; height: 28px; border: 2.5px solid #2b2b2b; border-radius: 16px;
  position: relative; }
.switch::after { content: ""; position: absolute; top: 3px; left: 4px; width: 17px; height: 17px;
  border-radius: 50%; background: #2b2b2b; }
.switch.on { background: #d7e6ff; } .switch.on::after { left: 27px; }
form { display: contents; }
.toggle { appearance: none; margin-left: auto; width: 54px; height: 28px; border: 2.5px solid #2b2b2b;
  border-radius: 16px; position: relative; cursor: pointer; flex: none; }
.toggle::after { content: ""; position: absolute; top: 3px; left: 4px; width: 17px; height: 17px;
  border-radius: 50%; background: #2b2b2b; }
.toggle:checked { background: #d7e6ff; } .toggle:checked::after { left: 27px; }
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
    "wifi": '<path d="M4 13a14 14 0 0 1 26 0M8 18a9 9 0 0 1 18 0M12.5 23a4 4 0 0 1 9 0"/><circle cx="17" cy="28" r="2"/>',
    "gear": '<circle cx="17" cy="17" r="5"/><path d="M17 3v5M17 26v5M3 17h5M26 17h5M7 7l4 4M23 23l4 4M27 7l-4 4M11 23l-4 4"/>',
    "printer": '<rect x="6" y="13" width="22" height="11" rx="2"/><path d="M10 13V5h14v8M10 21h14v8H10z"/>',
    "plus": '<path d="M17 6v22M6 17h22"/>',
    "bluetooth": '<path d="M10 11l14 12-7 6V5l7 6-14 12"/>',
    "network": '<circle cx="17" cy="17" r="12"/><path d="M5 17h24M17 5c-6 7-6 17 0 24M17 5c6 7 6 17 0 24"/>',
    "lock": '<rect x="8" y="15" width="18" height="14" rx="2"/><path d="M12 15v-4a5 5 0 0 1 10 0v4"/>',
    "battery": '<rect x="5" y="11" width="22" height="12" rx="2"/><path d="M29 15v4"/>',
    "apps": '<rect x="6" y="6" width="9" height="9"/><rect x="19" y="6" width="9" height="9"/><rect x="6" y="19" width="9" height="9"/><rect x="19" y="19" width="9" height="9"/>',
    "picture": '<rect x="5" y="7" width="24" height="20" rx="2"/><path d="M5 23l7-7 6 6 4-4 7 7"/>',
    "sound": '<path d="M6 13h5l7-6v20l-7-6H6zM23 12a7 7 0 0 1 0 10"/>',
    "home": '<path d="M5 17L17 6l12 11M9 14v14h16V14"/>',
    "search": '<circle cx="14" cy="14" r="8"/><path d="M20 20l8 8"/>',
    "person": '<circle cx="17" cy="11" r="5"/><path d="M7 29a10 10 0 0 1 20 0"/>',
    "board": '<rect x="5" y="6" width="24" height="22" rx="2"/><path d="M12 6v22M19 6v22"/>',
}
ALIASES = {"settings": "gear", "internet": "network", "ethernet": "network", "hotspot": "wifi", "security": "lock",
           "display": "picture", "audio": "sound", "account": "person", "devices": "bluetooth"}  # fmt: skip


def icon(word: str) -> str:
    key = ALIASES.get(word.lower().strip(), word.lower().strip())
    body = ICONS.get(key)
    if body is None:
        return ""
    return (
        '<svg class="icon" viewBox="0 0 34 34" fill="none" stroke="#2b2b2b" stroke-width="2.2" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{body}</svg>'
    )


def _item_html(item: dict[str, Any], goes_to: str | None = None) -> str:
    label, kind = escape(item["label"]), item["kind"]
    detail = item.get("detail", "")
    sub = (
        f'<span class="sub">{escape(detail)}</span>'
        if detail and detail != item["label"]
        else ""
    )
    text = f"<span>{label}{sub}</span>"
    if kind == "toggle":
        # A native checkbox with role=switch: a click changes its checked state without any script.
        checked = " checked" if item.get("on") else ""
        return (
            f'<label class="item wobble">{icon(item.get("icon", ""))}{text}'
            f'<input type="checkbox" role="switch" class="toggle" aria-label="{label}"{checked}></label>'
        )
    if kind == "text_field":
        return f'<label class="field">{label}<input class="wobble" aria-label="{label}" value=""></label>'
    if kind == "text":
        return f'<div class="item wobble text">{text}</div>'
    if kind == "tab":
        return f'<button class="tab wobble" role="tab">{label}</button>'
    button = f'<button class="item wobble">{icon(item.get("icon", ""))}{text}</button>'
    if goes_to:
        # The step's target opens the next sketch screen: a form, so the page needs no script.
        return f'<form action="{escape(goes_to)}" method="get">{button}</form>'
    return button


def screen_html(
    frame: str, screen: dict[str, Any], site: str, links: dict[str, str] | None = None
) -> str:
    links = links or {}

    def item_html(i: dict[str, Any]) -> str:
        return _item_html(i, links.get(i["label"]))

    tabs = [i for i in screen["items"] if i["kind"] == "tab"]
    rest = [i for i in screen["items"] if i["kind"] != "tab"]
    tab_row = (
        f'<div class="tabs" role="tablist">{"".join(item_html(t) for t in tabs)}</div>'
        if tabs
        else ""
    )
    items = f'<div class="items">{"".join(item_html(i) for i in rest)}</div>'
    title = f"<h1>{escape(screen['title'])}</h1>"
    layout = screen["layout"]
    if layout == "sidebar" and screen.get("sidebar"):
        side = "".join(
            item_html({"label": s, "kind": "menu_item", "icon": "", "detail": ""})
            for s in screen["sidebar"]
        )
        body = f'{title}<div class="sidebar-layout"><nav class="side">{side}</nav><div class="main">{tab_row}{items}</div></div>'
    elif layout == "dialog":
        body = f'<div class="dim"></div><div class="dialog wobble" role="dialog" aria-label="{escape(screen["title"])}">{title}{tab_row}{items}</div>'
    else:
        body = f'<div class="{layout}">{title}{tab_row}{items}</div>'
    chrome = ""
    if frame == "phone":
        chrome = '<div class="bar"><span>9:41</span><span>▂▄▆ ◔</span></div>'
    elif frame == "desktop":
        chrome = f'<div class="titlebar"><span>{escape(screen["title"])}</span></div>'
    elif frame == "browser":
        chrome = f'<div class="titlebar"><span class="dot"></span><span class="dot"></span><span class="dot"></span><span class="urlbar">{escape(site)}</span></div>'
    stand = '<div class="tv-stand wobble"></div>' if frame == "tv" else ""
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{escape(screen['title'])} (sketch)</title><style>{CSS}</style></head><body>"
        '<div class="note" aria-hidden="true">Sketch · your screen should look roughly like this</div>'
        f'<main class="frame wobble {frame}">{chrome}<div class="content">{body}</div></main>{stand}'
        "</body></html>\n"
    )


async def main(tasks: list[str]) -> None:
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1280, "height": 800})
        for task in tasks:
            data = load(f"draft-{task}.json")
            draft = data["draft"]
            # The device type comes from the user's request, never from the LLM (qwen drew a TV as a window).
            draft["frame"] = FRAMES[task.split("-")[0]]
            draft, problems = repair(draft)
            save(f"drawn-{task}.json", {"problems": problems, "draft": draft})
            print(task, "moved", draft["repaired_moves"], "problems", problems)
            site = data["url"].split("/")[2] if draft["frame"] == "browser" else ""
            out = SCREENS / task
            out.mkdir(parents=True, exist_ok=True)
            for screen in draft["screens"]:
                html = screen_html(
                    draft["frame"],
                    screen,
                    site.replace("support.atlassian.com", "trello.com"),
                    links(task, draft).get(screen["id"]),
                )
                (out / f"{screen['id']}.html").write_text(html, encoding="utf-8")
                await page.set_content(html)
                await page.screenshot(path=str(out / f"{screen['id']}.png"))
            print(task, len(draft["screens"]), "screens ->", out)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["windows", "android", "tv", "tv-2022", "trello"]))
